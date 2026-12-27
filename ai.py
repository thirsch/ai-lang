#!/usr/bin/env python3
"""ai-lang: check, interpret, serve, test, extract contexts and transpile to PHP."""

import argparse
import json
import sys
from pathlib import Path

from lark import Lark, UnexpectedInput
from checking import check
from interpreter import external, run, test
from language import BUILTINS, Program, qualified

PARSER = Lark.open(
    str(Path(__file__).with_name("ai.lark")),
    parser="lalr", lexer="basic", start=["program", "context"],
    maybe_placeholders=False, propagate_positions=True,
)


def references(module, tree):
    for ref in tree.iter_subtrees():
        if ref.data in ("path", "upper"):
            if len(ref.children) == 1 and ref.children[0] in BUILTINS:
                continue
            yield qualified(module, ref)


class Project:
    def __init__(self, sources):
        self.modules = {}
        self.symbols = {}
        self.examples = {}
        pending = list(sources)
        server = Path(__file__).resolve().with_name("stdlib") / "server.ai"
        included = any(Path(str(path)).resolve() == server for path, _ in pending)
        for filename, code in pending:
            try:
                module, = PARSER.parse(code, start="program").children
            except UnexpectedInput as exc:
                raise ValueError(f"{filename}: {exc}") from exc
            name, *decls = module.children
            if name == "server" and Path(str(filename)).resolve() != server:
                raise ValueError(f"{filename}: module server is reserved for the standard library")
            if not included and any(
                ref.startswith("server::") for ref in references(name, module)
            ):
                pending.append((server, server.read_text(encoding="utf-8")))
                included = True
            if name in self.modules:
                raise ValueError(f"{filename}: duplicate module {name}")
            self.modules[name] = code, decls
            for decl in decls:
                if decl.data == "stub":
                    raise ValueError(f"{filename}: stub outside context")
                if decl.data == "example":
                    sample = decl.children[0]
                    target = sample.children[0].children[0]
                    if len(target.children) != 1:
                        raise ValueError(f"{filename}: examples must be local")
                    self.examples.setdefault(qualified(name, target), []).append(decl)
                    continue
                if decl.data in ("port", "function"):
                    sig = decl.children[0]
                    names = [sig.children[0]]
                    if decl.data == "port" and any(sig.find_data("path")):
                        raise ValueError(f"{filename}: port with effect list")
                else:
                    names = [decl.children[0]]
                    names.extend(v.children[0] for v in decl.find_data("variant"))
                for ident in names:
                    key = f"{name}::{ident}"
                    if key in self.symbols or ident in BUILTINS:
                        raise ValueError(f"{filename}: duplicate or reserved {key}")
                    self.symbols[key] = decl

        for name, (_, decls) in self.modules.items():
            for decl in decls:
                for key in references(name, decl):
                    if key not in self.symbols:
                        raise ValueError(f"@{name}:{decl.meta.line}: unknown {key}")
        for key in self.examples:
            self.function(key)

    def function(self, key):
        decl = self.symbols.get(key)
        if decl is None or decl.data != "function":
            raise ValueError(f"expected function: {key}")
        return decl

    def context(self, targets):
        # Select all roots first: recursion must never downgrade a body to a stub.
        selected = {}
        pending = []
        for key in targets:
            module = key.split("::")[0]
            for node in [self.function(key), *self.examples.get(key, [])]:
                selected[id(node)] = node
                pending.append((module, node))
        while pending:
            module, node = pending.pop()
            for key in references(module, node):
                decl = self.symbols[key]
                if id(decl) in selected:
                    continue
                part = decl.children[0] if decl.data == "function" else decl
                selected[id(decl)] = part
                pending.append((key.split("::")[0], part))

        lines = []
        for module, (code, decls) in sorted(self.modules.items()):
            parts = [selected[id(d)] for d in decls if id(d) in selected]
            if parts:
                lines.append(f"@{module};")
            for part in parts:
                text = code[part.meta.start_pos:part.meta.end_pos]
                compact = "".join(PARSER.lex(text))
                lines.append(compact + (";" if part.data == "signature" else ""))
        result = "\n".join(lines) + "\n"
        PARSER.parse(result, start="context")
        return result


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)  # I has no fixed decimal precision.
    cli = argparse.ArgumentParser(description=__doc__)
    version = Path(__file__).with_name("VERSION").read_text(encoding="ascii").strip()
    cli.add_argument("--version", action="version", version=f"ai-lang {version}")
    commands = cli.add_subparsers(dest="command", required=True)
    for command in ("check", "ctx", "run", "test", "transpile", "serve"):
        sub = commands.add_parser(command)
        sub.add_argument("source", type=Path, help=".ai file or project directory")
        if command == "ctx":
            sub.add_argument("targets", nargs="+", metavar="module::function")
        if command == "run":
            sub.add_argument("function", metavar="module::function")
            sub.add_argument("args", nargs="?", default="[]", help="JSON array")
            sub.add_argument("--replay", default="[]", help="JSON array of [port,args,reply]")
        if command == "serve":
            sub.add_argument("handler", metavar="module::handler")
            sub.add_argument("--port", type=int, default=8080)
            sub.add_argument("--db", type=Path, help="SQLite file for server::load and server::save")
        if command == "transpile":
            sub.add_argument("-o", "--output", type=Path, help="PHP file (default: stdout)")
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--cli", action="store_true", help="include JSON CLI, host adapters and tests")
            mode.add_argument("--http", metavar="module::handler", help="emit an HTTP entry point")
            sub.add_argument("--native-int", action="store_true",
                             help="use direct PHP arithmetic; all values must fit signed 64-bit integers")
    args = cli.parse_args()
    files = [args.source] if args.source.is_file() else sorted(args.source.rglob("*.ai"))
    if not files:
        cli.error("no .ai files found")
    try:
        project = Project((p, p.read_text(encoding="utf-8")) for p in files)
        if args.command == "ctx":
            print(project.context(args.targets), end="")
            return
        program = check(Program(project))
        if args.command == "check":
            print(f"{len(project.modules)} modules: syntax, types and effects OK")
        elif args.command == "test":
            print(f"{test(program)} tests passed")
        elif args.command == "run":
            result = run(program, args.function, json.loads(args.args), json.loads(args.replay))
            print(json.dumps(external(result), ensure_ascii=False, separators=(",", ":")))
        elif args.command == "serve":
            from server_host import serve
            serve(program, args.handler, args.port, args.db)
        elif args.command == "transpile":
            from transpiler import transpile
            code = transpile(program, cli=args.cli, native_int=args.native_int, http=args.http)
            if args.output:
                if args.output.resolve() in {file.resolve() for file in files}:
                    cli.error("output would overwrite a source file")
                args.output.write_text(code, encoding="utf-8")
            else:
                print(code, end="")
    except (ValueError, OSError, RecursionError, OverflowError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
