"use strict";
const {execFile} = require("node:child_process");
const {promisify} = require("node:util");
const path = require("node:path");
const fs = require("node:fs");
const symbols = require("./symbols");
const exec = promisify(execFile);
const language = "ai-lang";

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
  async function refresh(doc) {
    if (doc.languageId !== language || doc.uri.scheme !== "file" || !vscode.workspace.isTrusted) return;
    const cwd = projectRoot(doc);
    if (!state.has(cwd)) {
      const diagnostics = vscode.languages.createDiagnosticCollection();
      state.set(cwd, {diagnostics, index: [], revision: 0});
      context.subscriptions.push(diagnostics);
    }
    const project = state.get(cwd);
    const revision = ++project.revision;
    const exe = vscode.workspace.getConfiguration(language).get("executable", "ai");
    const run = async args => {
      try {
        const result = await exec(exe, args, {cwd, timeout: 10000, maxBuffer: 8*1024*1024});
        return JSON.parse(result.stdout);
      } catch (e) {
        if (args[0] === "check" && e.code === 1 && e.stdout) return JSON.parse(e.stdout);
        throw e;
      }
    };
    try {
      const report = await run(["check", ".", "--json"]);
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
      if (report.ok) {
        const index = await run(["symbols", "."]);
        if (project.revision === revision) project.index = index;
      }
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
    vscode.workspace.onDidSaveTextDocument(refresh)
  );
  vscode.workspace.textDocuments.forEach(refresh);
}

module.exports = {activate};
