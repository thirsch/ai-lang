"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const {activate} = require("../editors/vscode/extension");
const symbols = require("../editors/vscode/symbols");
const index = JSON.parse(execFileSync(process.env.PYTHON || "python3", ["ai.py", "symbols", "examples"]));

test("symbols from the compiler provide snippets and definitions", () => {
  const owner = symbols.moduleOf("// hello\n@store;\n");
  assert.equal(owner, "store");
  const options = symbols.completions(index, owner, "a=bill::to");
  assert.ok(options.every(item => item.symbol.module === "bill"));
  const total = options.find(item => item.name === "total");
  assert.equal(total.insert, "total(${1:xs})");
  assert.equal(total.symbol.signature, "total(xs:[Line]):I!Fault");
  assert.equal(symbols.find(index,owner,"bill::total"), total.symbol);
  assert.equal(symbols.find(index,owner,"load").kind, "port");
  assert.equal(symbols.find(index,owner,"bill::Missing").kind, "variant");
  assert.equal(symbols.offset("a🌐x",3),3);
});

test("generic functions and specialized variants use compiler names", () => {
  const items = JSON.parse(execFileSync(process.env.PYTHON || "python3", ["ai.py", "symbols", "samples/generics"]));
  const head = symbols.completions(items,"collections","").find(item => item.name === "head");
  assert.equal(head.insert, "head(${1:xs},${2:other})");
  assert.equal(head.symbol.signature, "head[T](xs:[T],other:T):T");
  assert.equal(symbols.find(items,"collections","Amount").kind, "variant");
  assert.equal(symbols.find(items,"collections","First"), undefined);
});

test("open and save: diagnostics, completion and last valid index", async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "ai-editor-"));
  t.after(() => fs.rmSync(dir, {recursive:true, force:true}));
  const file = path.join(dir, "main.ai");
  const errors = [];
  const providers = {};
  const doc = {
    uri: {scheme:"file", fsPath:file}, languageId:"ai-lang", lineCount:1,
    lineAt: () => ({text:doc.getText()}),
    getText: () => fs.readFileSync(file, "utf8"),
    getWordRangeAtPosition: p => p,
  };
  const api = {
    workspace: {
      isTrusted:true, textDocuments:[], getWorkspaceFolder:() => undefined,
      getConfiguration:() => ({get:() => path.resolve("ai")}),
      openTextDocument:async () => doc,
      onDidOpenTextDocument:f => { providers.open = f; },
      onDidChangeTextDocument:f => { providers.change = f; },
      onDidCloseTextDocument:() => {},
      onDidSaveTextDocument:f => { providers.save = f; }
    },
    window:{createOutputChannel:() => ({appendLine:msg => assert.fail(msg)})},
    languages:{
      createDiagnosticCollection:() => ({
        clear:() => {errors.length = 0;},
        set:(uri,items) => {assert.equal(uri.fsPath,file); errors.push(...items);}
      }),
      registerCompletionItemProvider:(_, p) => { providers.complete = p.provideCompletionItems; },
      registerHoverProvider:() => {}, registerDefinitionProvider:() => {}
    },
    Uri:{file:fsPath => ({fsPath})}, DiagnosticSeverity:{Error:0},
    Position:class {constructor(line, character) {Object.assign(this,{line,character});}},
    Diagnostic:class {constructor(range, message) {Object.assign(this,{range,message});}},
    CompletionItem:class {constructor(label) {this.label = label;}},
    CompletionItemKind:{Function:1}, SnippetString:class {}
  };
  const subscriptions = [];
  t.after(() => subscriptions.forEach(s => s?.dispose?.()));
  activate({subscriptions}, api);
  fs.writeFileSync(file, "@main;value():I=3;");
  await providers.open(doc);
  const labels = () => providers.complete(doc,{character:0}).map(c => c.label);
  assert.deepEqual(labels(),["value"]);
  const invalid = '@main;value():S="🌐"++missing();';
  doc.isDirty = true;
  doc.getText = () => invalid;
  api.workspace.textDocuments = [doc];
  await providers.open(doc);
  assert.equal(fs.readFileSync(file,"utf8"),"@main;value():I=3;");
  assert.equal(errors.length,1);
  assert.equal(errors[0].range.character,invalid.indexOf("missing"));
  assert.deepEqual(labels(),["value"]);
  doc.isDirty = false;
  doc.getText = () => fs.readFileSync(file,"utf8");
  fs.writeFileSync(file, "@main;renamed():I=4;");
  await providers.save(doc);
  assert.deepEqual(errors,[]);
  assert.deepEqual(labels(),["renamed"]);
});
