"use strict";

function moduleOf(text) {
  return text.match(/^(?:\s|\/\/[^\n]*\n)*@([a-z]\w*)\s*;/)?.[1];
}

function completions(index, owner, prefix) {
  const qualifier = prefix.match(/([a-z]\w*)::\w*$/)?.[1];
  return index.filter(s => !qualifier || s.module === qualifier).map(s => {
    const name = qualifier || owner === s.module ? s.name : `${s.module}::${s.name}`;
    const callable = s.kind === "function" || s.kind === "port";
    const args = s.params.map((p, i) => "${" + (i + 1) + ":" + p + "}").join(",");
    return { name, symbol: s, insert: callable ? `${name}(${args})` : name };
  });
}

function find(index, owner, word) {
  const qualified = word.includes("::") ? word : `${owner}::${word}`;
  return index.find(s => `${s.module}::${s.name}` === qualified);
}

// Compiler columns count Unicode scalars, VS Code uses UTF-16 offsets.
function offset(line, column) {
  return Array.from(line).slice(0, column - 1).join("").length;
}

module.exports = {moduleOf, completions, find, offset};
