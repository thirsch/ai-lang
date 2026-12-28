"use strict";
const {spawn} = require("node:child_process");
const {createInterface} = require("node:readline");
const path = require("node:path");
const fs = require("node:fs");
const symbols = require("./symbols");
const language = "ai-lang";

function worker(exe, cwd, log) {
  const child = spawn(exe, ["check", ".", "--editor-stream"], {cwd});
  const pending = [];
  const output = createInterface({input:child.stdout});
  let stopped = false;
  function stop(error = new Error("compiler stopped")) {
    if (stopped) return;
    stopped = true;
    for (const request of pending.splice(0)) {
      clearTimeout(request.timer);
      request.reject(error);
    }
    output.close();
    child.kill();
  }
  child.on("error", stop);
  child.stdin.on("error", stop);
  child.stderr.on("data", data => log.appendLine(data.toString()));
  child.on("close", () => stop());
  output.on("line", line => {
    if (!pending.length) return;
    const request = pending.shift();
    clearTimeout(request.timer);
    try { request.resolve(JSON.parse(line)); }
    catch (error) { request.reject(error); stop(error); }
  });
  return {
    exe, stop, get stopped() { return stopped; },
    check(edits) {
      return new Promise((resolve,reject) => {
        const timer = setTimeout(() => stop(new Error("compiler timeout")), 10000);
        pending.push({resolve,reject,timer});
        child.stdin.write(JSON.stringify(edits) + "\n");
      });
    }
  };
}

function root(document, workspace) {
  let dir = path.dirname(document.uri.fsPath);
  if (!workspace) return dir;
  while (dir !== workspace.uri.fsPath && path.dirname(dir) !== dir) {
    if (fs.existsSync(path.join(dir, "ai.json"))) return dir;
    dir = path.dirname(dir);
  }
  return workspace.uri.fsPath;
}

function activate(context, vscode = require("vscode")) {
  if (!vscode.workspace.isTrusted) return;
  const projectRoot = doc => root(doc, vscode.workspace.getWorkspaceFolder(doc.uri));
  const state = new Map();
  const log = vscode.window.createOutputChannel("ai-lang");
  context.subscriptions.push(log);
  const matches = {language, scheme:"file"};
  const info = doc => [state.get(projectRoot(doc))?.index || [], symbols.moduleOf(doc.getText())];
  const lookup = (doc, pos) => {
    const range = doc.getWordRangeAtPosition(pos, /(?:[a-z]\w*::)?[a-zA-Z]\w*/);
    return range && symbols.find(...info(doc), doc.getText(range));
  };
  async function refresh(doc, deferred = false) {
    if (doc.languageId !== language || doc.uri.scheme !== "file" || !vscode.workspace.isTrusted) return;
    const cwd = projectRoot(doc);
    if (!state.has(cwd)) {
      const diagnostics = vscode.languages.createDiagnosticCollection();
      state.set(cwd, {diagnostics, index: [], revision: 0});
      context.subscriptions.push(diagnostics, {dispose() {
        const project = state.get(cwd);
        clearTimeout(project.timer);
        project.worker?.stop();
      }});
    }
    const project = state.get(cwd);
    const revision = ++project.revision;
    clearTimeout(project.timer);
    if (deferred) {
      project.timer = setTimeout(() => refresh(doc), 300);
      return;
    }
    const edits = {};
    for (const other of vscode.workspace.textDocuments) {
      if (other.isDirty && other.languageId === language && other.uri.scheme === "file" &&
          projectRoot(other) === cwd && fs.existsSync(other.uri.fsPath)) {
        edits[other.uri.fsPath] = other.getText();
      }
    }
    const exe = vscode.workspace.getConfiguration(language).get("executable", "ai");
    try {
      if (project.worker?.exe !== exe || project.worker.stopped) {
        project.worker?.stop();
        project.worker = worker(exe,cwd,log);
      }
      const report = await project.worker.check(edits);
      if (project.revision !== revision) return;
      project.diagnostics.clear();
      for (const d of report.diagnostics) {
        if (!d.file) { log.appendLine(d.message); continue; }
        const uri = vscode.Uri.file(path.resolve(cwd,d.file));
        const text = await vscode.workspace.openTextDocument(uri);
        if (project.revision !== revision || d.line > text.lineCount) return;
        const col = symbols.offset(text.lineAt(d.line-1).text, d.column);
        const pos = new vscode.Position(d.line-1,col);
        const range = text.getWordRangeAtPosition(pos) || new vscode.Range(pos,pos.translate(0,1));
        const item = new vscode.Diagnostic(range,d.message,vscode.DiagnosticSeverity.Error);
        item.source = language;
        item.code = d.kind;
        project.diagnostics.set(uri,[item]);
      }
      if (report.ok) project.index = report.symbols;
    } catch (e) {log.appendLine(`${cwd}: ${e.message}`);}
  }
  context.subscriptions.push(
    vscode.languages.registerCompletionItemProvider(matches, {
      provideCompletionItems(doc,pos) {
        const prefix = doc.lineAt(pos).text.slice(0,pos.character);
        return symbols.completions(...info(doc),prefix).map(({name,symbol,insert}) => {
          const item = new vscode.CompletionItem(name, insert === name ?
            vscode.CompletionItemKind.Struct : vscode.CompletionItemKind.Function);
          item.detail = symbol.signature;
          item.insertText = new vscode.SnippetString(insert);
          return item;
        });
      }
    },":"),
    vscode.languages.registerHoverProvider(matches, {
      provideHover(doc,pos) {
        const s = lookup(doc,pos);
        if (s) return new vscode.Hover(new vscode.MarkdownString().appendCodeblock(s.signature,language));
      }
    }),
    vscode.languages.registerDefinitionProvider(matches, {
      provideDefinition(doc,pos) {
        const s = lookup(doc,pos);
        if (s && fs.existsSync(s.file)) {
          const uri = vscode.Uri.file(s.file);
          return vscode.workspace.openTextDocument(uri).then(text => {
            if (s.line > text.lineCount) return;
            const line = text.lineAt(s.line-1).text;
            return new vscode.Location(uri,new vscode.Position(s.line-1,symbols.offset(line,s.column)));
          });
        }
      }
    }),
    vscode.workspace.onDidOpenTextDocument(refresh),
    vscode.workspace.onDidChangeTextDocument(event => refresh(event.document,true)),
    vscode.workspace.onDidCloseTextDocument(doc => refresh(doc,true)),
    vscode.workspace.onDidSaveTextDocument(refresh)
  );
  vscode.workspace.textDocuments.forEach(doc => refresh(doc,true));
}

module.exports = {activate};
