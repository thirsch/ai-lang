#!/usr/bin/env python3
"""ai-lang: create, check, run, test and compile typed .ai programs."""

import argparse
import json
import os
import sys
from difflib import get_close_matches
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from lark import Lark, UnexpectedInput
from checking import check
from interpreter import external, run, test
from language import BUILTINS, Diagnostic, Program, qualified
import packages
import registry

@lru_cache(maxsize=1)
def parser():
    return Lark.open(
        str(Path(__file__).with_name("ai.lark")),
        parser="lalr", lexer="basic", start=["program", "context", "expr", "example"],
        maybe_placeholders=False, propagate_positions=True,
    )


def __getattr__(name):
    # Keep the existing Python API without building the grammar during `ai exec`.
    if name == "PARSER":
        return parser()
    raise AttributeError(name)


def reference_sites(module, tree):
    params = {name for node in tree.find_data("parameters") for name in node.children}
    for ref in tree.iter_subtrees():
        if ref.data in ("path", "upper"):
            if len(ref.children) == 1 and (ref.children[0] in BUILTINS or ref.children[0] in params):
                continue
            yield qualified(module, ref), ref.meta


def references(module, tree):
    return (key for key, _ in reference_sites(module, tree))


def syntax_error(source, exc):
    _, text = source
    token = getattr(exc, "token", None)
    if token is None:
        message = f"unexpected character {exc.char!r}"
        if exc.char == "/":
            message += "; use div(a,b) for division"
        return Diagnostic("syntax", source, exc, message)
    location = exc
    if token.type == "$END":
        message = "unexpected end of file"
        location = SimpleNamespace(line=text.count("\n") + 1, column=len(text.rpartition("\n")[2]) + 1)
    else:
        message = f"unexpected {str(token)!r}"
    expected = exc.expected or set()
    if {"NAME", "INT", "STRING"} <= expected:
        message += "; expected an expression"
    elif 0 < len(expected) <= 5:
        names = {t.name: repr(t.pattern.value) for t in parser().terminals if t.pattern.type == "str"}
        names.update(NAME="a name", TYPE="a type name")
        message += "; expected " + " or ".join(sorted(names.get(t, t) for t in expected))
    elif token.type == "$END" and "SEMICOLON" in expected:
        message += "; check for a missing ';'"
    return Diagnostic("syntax", source, location, message)


class Project:
    references = staticmethod(references)
    parser = staticmethod(parser)

    def __init__(self, sources, *, parse_cache=None):
        self.modules = {}
        self.sources = {}
        self.symbols = {}
        self.examples = {}
        server = Path(__file__).resolve().with_name("stdlib") / "server.ai"
        # A standalone CLI checking a checkout has its own copy of the stdlib.
        # Only accept a checkout copy when it matches the bundled module exactly.
        pending = [(server if Path(str(path)).parts[-2:] == ("stdlib", "server.ai")
                    and code.replace("\r\n", "\n") == server.read_text(encoding="utf-8") else path, code)
                   for path, code in sources]
        included = any(Path(str(path)).resolve() == server for path, _ in pending)
        for filename, code in pending:
            source = filename, code
            try:
                if parse_cache is not None and source in parse_cache:
                    module = parse_cache[source]
                else:
                    module, = parser().parse(code, start="program").children
                    if parse_cache is not None:
                        parse_cache[source] = module
            except UnexpectedInput as exc:
                raise syntax_error(source, exc) from exc
            name, *decls = module.children
            if name == "server" and Path(str(filename)).resolve() != server:
                raise Diagnostic("declaration", source, name, "module server is reserved for the standard library")
            if not included and any(
                ref.startswith("server::") for ref in references(name, module)
            ):
                pending.append((server, server.read_text(encoding="utf-8")))
                included = True
            if name in self.modules:
                raise Diagnostic("declaration", source, name, f"duplicate module {name}")
            self.sources[name] = source
            self.modules[name] = code, decls
            for decl in decls:
                if decl.data == "stub":
                    raise Diagnostic("declaration", source, decl.meta, "stub outside context")
                if decl.data == "example":
                    sample = decl.children[0]
                    target = sample.children[0].children[0]
                    if len(target.children) != 1:
                        raise Diagnostic("declaration", source, decl.meta, "examples must be local")
                    self.examples.setdefault(qualified(name, target), []).append(decl)
                    continue
                if decl.data in ("port", "function"):
                    sig = decl.children[0]
                    names = [sig.children[0]]
                    if decl.data == "port" and any(sig.find_data("path")):
                        raise Diagnostic("effects", source, decl.meta, "port with effect list")
                else:
                    names = [decl.children[0]]
                    if decl.data == "union":
                        names.extend(v.children[0] for v in decl.find_data("variant"))
                    if decl.data == "specialization":
                        for tags in decl.find_data("tags"):
                            names.extend(tags.children)
                for ident in names:
                    key = f"{name}::{ident}"
                    if key in self.symbols or ident in BUILTINS:
                        raise Diagnostic("declaration", source, ident, f"duplicate or reserved {key}")
                    self.symbols[key] = decl

        for name, (_, decls) in self.modules.items():
            for decl in decls:
                for key, location in reference_sites(name, decl):
                    if key not in self.symbols:
                        near = get_close_matches(key, self.symbols, n=1, cutoff=.75)
                        hint = f"; did you mean {near[0]}?" if near else ""
                        raise Diagnostic("name", self.sources[name], location, f"unknown {key}{hint}")
        for key in self.examples:
            if key not in self.symbols or self.symbols[key].data != "function":
                raise Diagnostic("name", self.sources[key.split("::")[0]], self.examples[key][0].meta,
                                 f"expected function: {key}")

    def function(self, key):
        decl = self.symbols.get(key)
        if decl is None or decl.data != "function":
            raise ValueError(f"expected function: {key}")
        return decl

    def index(self):
        """Return source declarations for navigation and completion in editors."""
        for key, decl in self.symbols.items():
            module, name = key.split("::")
            path, text = self.sources[module]
            head = decl.children[0] if decl.data in ("function", "port") else decl
            token = head.children[0]
            kind = str(decl.data)
            if kind == "union" and token != name:
                token = next(v.children[0] for v in decl.children[1:] if v.children[0] == name)
                kind = "variant"
            if kind == "specialization" and token != name:
                token = next(t for t in head.children[-1].children if t == name)
                kind = "variant"
            signature = text[head.meta.start_pos:head.meta.end_pos]
            params = [str(n.children[0]) for n in head.children if getattr(n, "data", None) == "field"]
            yield dict(module=module, name=name, kind=kind, signature=signature, params=params,
                       file=str(Path(path).resolve()), line=token.line, column=token.column)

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
                compact = "".join(parser().lex(text))
                lines.append(compact + (";" if part.data == "signature" else ""))
        result = "\n".join(lines) + "\n"
        parser().parse(result, start="context")
        return result


def init(directory):
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError(f"{directory}: expected a new or empty project directory")
    path = directory / "main.ai"
    with path.open("x", encoding="utf-8") as file:
        file.write('@main;\n\nmain():S="Hello, ai-lang!";\n#main()="Hello, ai-lang!";\n')
    packages.init(directory)
    print(f"Created {path}")
    print(f"Next: ai test {directory}  |  ai run {directory}  |  ai build {directory}")


def overlays(sources, text):
    """Apply unsaved edits only to files already found in this project."""
    data = json.loads(text)
    if not isinstance(data, dict) or not all(isinstance(value, str) for value in data.values()):
        raise ValueError("editor input must be a JSON object mapping file paths to source text")
    pending = {Path(path).resolve(): body for path, body in data.items()}
    updated = [(path, pending.pop(path.resolve(), body)) for path, body in sources]
    if pending:
        raise ValueError(f"{next(iter(pending))}: outside the project source set")
    return updated


class Editor:
    """Keep one successful snapshot per worker. No cached data is written to disk."""

    def __init__(self):
        self.parsed = {}
        self.interfaces = None
        self.bodies = {}
        self.sources = {}

    def report(self, root, edits, *, new_files=(), sources=None):
        sources = packages.sources(root) if sources is None else list(sources)
        for path in new_files:
            if not path.is_relative_to(root) or path.suffix != ".ai":
                raise ValueError(f"{path}: outside the project source set")
            sources.append((path, ""))
        sources = overlays(sources, edits)
        if not sources:
            raise ValueError(f"{root}: no .ai files found")
        parsed = self.parsed.copy()
        project = Project(sources, parse_cache=parsed)
        symbols = list(project.index())
        interfaces = [(s["module"], s["name"], s["kind"], s["signature"]) for s in symbols]
        # A declaration change can affect inferred fields or calls anywhere.
        # Reuse typed bodies only when every public signature is unchanged.
        unchanged = {name for name, source in project.sources.items() if self.sources.get(name) == source}
        bodies = {key: pair for key, pair in self.bodies.items()
                  if key.partition("::")[0] in unchanged} if self.interfaces == interfaces else {}
        reused = len(bodies)
        self.program = check(Program(project), body_cache=bodies)
        self.project = project
        self.bodies, self.interfaces, self.sources = bodies, interfaces, project.sources
        self.parsed = {source: parsed[source] for source in project.sources.values()}
        return dict(ok=True, modules=len(project.modules), diagnostics=[], symbols=symbols, reused=reused)


def failure(exc):
    details = getattr(exc, "details", dict(kind="input", message=str(exc)))
    return dict(ok=False, diagnostics=[details])


def editor_stream(root):
    worker = Editor()
    for raw in sys.stdin.buffer:
        try:
            report = worker.report(root, raw.decode("utf-8"))
        except (ValueError, OSError, RecursionError, OverflowError) as exc:
            report = failure(exc)
        print(json.dumps(report), flush=True)


def response_options(sub, *, default, context=False):
    mode = sub.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", default=default, help="emit a JSON response")
    mode.add_argument("--format", choices=("json", "toon", "auto"), help="structured response format")
    sub.add_argument("--encoding", default="utf8",
                     help="utf8 bytes (default) or o200k_base tokens for auto" +
                          (" and context budgets" if context else ""))


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)  # I has no fixed decimal precision.
    cli = argparse.ArgumentParser(prog="ai", description=__doc__)
    version = Path(__file__).with_name("VERSION").read_text(encoding="ascii").strip()
    cli.add_argument("--version", action="version", version=f"ai-lang {version}")
    commands = cli.add_subparsers(dest="command", required=True)
    lsp = commands.add_parser("lsp", help="serve the Language Server Protocol on stdin/stdout")
    lsp.add_argument("source", type=Path, nargs="?", help="project (defaults to the client root)")
    for action in ("agent", "edit", "fix"):
        sub = commands.add_parser(action, help={
            "agent": "serve checked agent requests as JSON lines",
            "edit": "verify a function body and optional examples from stdin",
            "fix": "verify a unique syntax repair",
        }[action])
        sub.add_argument("source", type=Path)
        if action == "edit":
            sub.add_argument("target", metavar="module::function")
        sub.add_argument("--write", action="store_true", help="permit verified changes to local source")
        if action == "agent":
            response_options(sub, default=True)
        else:
            sub.add_argument("--json", action="store_true", default=True, help="JSON responses (default)")
        sub.add_argument("--limit", type=int, default=1000000, help="VM instructions per example")
    new = commands.add_parser("init", help="create a project with an executable example")
    new.add_argument("directory", type=Path, nargs="?", default=Path("."))
    search = commands.add_parser("search", help="search a static package registry")
    search.add_argument("query", nargs="?", default="")
    registry_options = dict(default=os.environ.get("AI_REGISTRY"), help="public, an HTTPS URL or a local directory")
    search.add_argument("--registry", **registry_options)
    for operation, summary in (("add", "add a local, std: or name@version dependency"),
                               ("remove", "remove a dependency by name"),
                               ("lock", "refresh reviewed dependency hashes"),
                               ("fetch", "restore packages from a reviewed lock"),
                               ("publish", "stage a tested package in a local registry directory"),
                               ("vendor", "export checked sources to a new directory")):
        sub = commands.add_parser(operation, help=summary)
        sub.add_argument("--project", dest="source", type=Path, default=Path("."))
        if operation in ("add", "remove"):
            sub.add_argument("dependency")
        if operation in ("add", "fetch", "lock"):
            sub.add_argument("--registry", **registry_options)
        if operation in ("vendor", "publish"):
            sub.add_argument("output", type=Path)
    vm_build = commands.add_parser("build-vm", help="build an independent native .pyz runner")
    vm_build.add_argument("-o", "--output", type=Path)
    vm_build.add_argument("--target", metavar="OS/ARCH")
    runner = commands.add_parser("exec", help="run a compiled .pyz with the bundled VM")
    runner.add_argument("archive", type=Path)
    runner.add_argument("args", nargs="?", default="[]", help="JSON argument array")
    runner.add_argument("--replay", default="[]", help="JSON array of [port,args,reply]")
    runner.add_argument("--limit", type=int, help="maximum VM instructions")
    for command, summary in {
        "check": "validate syntax, types and effects", "ctx": "extract function context",
        "snapshot": "print declaration fingerprints for --since",
        "impact": "find affected functions and tests",
        "explain": "print contracts, effects, references and test locations",
        "lint": "report functions without direct examples",
        "symbols": "print the project symbol index as JSON",
        "run": "execute a function (default: main::main)", "test": "execute inline examples",
        "debug": "step through a function with source breakpoints and ordered replay",
        "build": "compile an entry point to a .pyz or a native executable",
        "serve": "start a local HTTP server", "transpile": "export PHP",
    }.items():
        sub = commands.add_parser(command, help=summary)
        sub.add_argument("source", type=Path, help=".ai file or project directory",
                         nargs=None if command in ("ctx", "impact", "explain", "serve") else "?", default=Path("."))
        if command == "check":
            sub.add_argument("--json", action="store_true", help="emit machine-readable diagnostics")
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--editor", action="store_true", help="read unsaved files as JSON and return diagnostics and symbols")
            mode.add_argument("--editor-stream", action="store_true", help="check successive editor snapshots, one JSON object per line")
        if command in ("ctx", "explain"):
            sub.add_argument("targets", nargs="+", metavar="module::function")
        if command in ("ctx", "test", "impact", "lint"):
            response_options(sub, default=command not in ("ctx", "test"), context=command == "ctx")
        if command in ("explain", "snapshot"):
            sub.add_argument("--json", action="store_true", default=True, help="emit a JSON response")
        if command == "ctx":
            sub.add_argument("--budget", type=int, help="maximum context cost in the selected encoding")
            sub.add_argument("--expand", action="store_true", help="include related bodies that fit the budget")
        if command == "impact":
            sub.add_argument("targets", nargs="*", metavar="module::symbol")
        if command in ("impact", "test"):
            sub.add_argument("--since", type=Path, help="compare declarations against an ai snapshot")
        if command in ("run", "build", "debug"):
            sub.add_argument("function", nargs="?", default="main::main", metavar="module::function")
        if command == "build":
            sub.add_argument("-o", "--output", type=Path, help="output path (default: build/app.pyz)")
            sub.add_argument("--http", action="store_true", help="build a native HTTP server")
            sub.add_argument("--target", metavar="OS/ARCH", help="native cross-compilation target")
        if command in ("build", "test", "serve"):
            sub.add_argument("--native", action="store_true", help="compile to machine code using Go")
        if command == "test":
            sub.add_argument("--affected", nargs="+", metavar="module::symbol", help="select tests by change roots")
            sub.add_argument("--native-vm", action="store_true", help="test bytecode on the native VM")
        if command in ("run", "test"):
            sub.add_argument("--vm", action="store_true", help="execute on the bytecode VM")
            sub.add_argument("--limit", type=int, help="maximum VM instructions per invocation (implies --vm)")
        if command == "debug":
            sub.add_argument("-b", "--break", dest="breakpoints", action="append", default=[],
                             metavar="MODULE::FUNCTION|MODULE:LINE")
        if command in ("run", "debug"):
            sub.add_argument("args", nargs="?", default="[]", help="JSON array")
            sub.add_argument("--replay", default="[]", help="JSON array of [port,args,reply]")
        if command == "serve":
            sub.add_argument("handler", metavar="module::handler")
            sub.add_argument("--vm", action="store_true", help="compile the handler once at startup")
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
    if getattr(args, "registry", None) == "public":
        args.registry = registry.PUBLIC
    if getattr(args, "editor", False):
        args.json = True
    responses = None

    def emit(reply, *, compact=True):
        if responses:
            responses.write(reply)
        else:
            print(json.dumps(reply, separators=(",", ":") if compact else None))

    try:
        if getattr(args, "format", None):
            from agent_format import Responses
            args.json = True
            responses = Responses(args.format, args.encoding, args.command == "agent")
        if (args.command != "ctx" and getattr(args, "encoding", "utf8") != "utf8"
                and args.format != "auto"):
            raise ValueError("--encoding requires --format auto")
        if args.command == "lsp":
            from language_server import serve_stdio
            return serve_stdio(args.source, Editor())
        if args.command == "init":
            return init(args.directory)
        if args.command == "build-vm":
            from native_build import build_vm
            windows = args.target.startswith("windows/") if args.target else os.name == "nt"
            output = args.output or Path("build/ai-vm.exe" if windows else "build/ai-vm")
            build_vm(output, args.target)
            print(f"Built {output} (native VM)")
            return
        if args.command == "search":
            for spec in sorted(registry.index(args.registry)):
                if args.query.lower() in spec:
                    print(spec)
            return
        if args.command in ("add", "remove", "lock", "fetch"):
            return packages.change(args.source, args.command, getattr(args, "dependency", None),
                                   getattr(args, "registry", None))
        if args.command == "exec":
            from vm import execute
            result = execute(args.archive, json.loads(args.args), json.loads(args.replay), args.limit)
            print(json.dumps(external(result), ensure_ascii=False, separators=(",", ":")))
            return
        if getattr(args, "limit", None) is not None and args.limit < 1:
            raise ValueError("instruction limit must be positive")
        if getattr(args, "editor_stream", False):
            return editor_stream(args.source)
        if args.command in ("agent", "edit", "fix"):
            from agent_session import Session
            session = Session(args.source, Editor, failure, args.limit, args.write)
            if args.command == "agent":
                return session.stream(responses)
            if args.command == "fix":
                result = session.fix(args.write)
            else:
                data = json.loads(sys.stdin.buffer.read())
                if not isinstance(data, dict) or data.keys() - {"body", "replace", "examples", "revision"}:
                    raise ValueError("expected body or replace, optional examples and revision")
                result = session.request(dict(op="edit", targets=[args.target], write=args.write, **data))
            print(json.dumps(result, separators=(",", ":")))
            return
        if getattr(args, "editor", False):
            print(json.dumps(Editor().report(args.source, sys.stdin.buffer.read().decode("utf-8"))))
            return
        sources = packages.sources(args.source)
        if not sources:
            raise ValueError(f"{args.source}: no .ai files found")
        project = Project(sources)
        if args.command == "ctx" and not (args.json or args.expand or args.budget is not None or args.encoding != "utf8"):
            print(project.context(args.targets), end="")
            return
        if args.command == "symbols":
            print(json.dumps(list(project.index())))
            return
        program = check(Program(project))
        impact = None
        if (args.command in ("impact", "ctx", "snapshot", "explain", "lint")
                or args.command == "test" and (args.affected or args.since)):
            from agent_tools import Analysis, revision, select
            analysis = Analysis(project, program)
            if args.command == "ctx":
                result = analysis.context(args.targets, args.budget, args.encoding, args.expand)
                if args.json:
                    emit(dict(ok=True, revision=revision(project), **result))
                else:
                    sys.stdout.buffer.write(result["context"].encode())
                return
            if args.command in ("snapshot", "explain", "lint"):
                result = analysis.explain(args.targets) if args.command == "explain" else getattr(analysis, args.command)()
                emit(dict(ok=True, revision=revision(project), **result))
                return
            snapshot = json.loads(args.since.read_bytes()) if args.since else None
            if args.since and snapshot is None:
                raise ValueError("expected an ai snapshot")
            impact = analysis.impact(args.targets if args.command == "impact" else args.affected, snapshot)
            if args.command == "impact":
                emit(dict(ok=True, revision=revision(project), **impact))
                return
            program = select(program, impact)
        if args.command == "debug":
            from debugger import debug
            result = debug(program, project, args.function, json.loads(args.args),
                           json.loads(args.replay), args.breakpoints)
            if result is not None:
                print(json.dumps(external(result), ensure_ascii=False, separators=(",", ":")))
            return
        if args.command == "publish":
            data = packages.manifest(args.source)
            test(program)
            own = set(packages.files(args.source, package=True))
            return registry.publish(data, [text for path, text in sources if path in own], args.output)
        if args.command == "vendor":
            return packages.vendor(project, args.output)
        use_vm = getattr(args, "vm", False) or getattr(args, "limit", None) is not None
        if args.command == "build" and (args.http or args.target) and not args.native:
            raise ValueError("--http and --target require --native")
        if getattr(args, "native", False) or getattr(args, "native_vm", False):
            from native_build import build_native, serve_native, test_native
            if use_vm or args.native and getattr(args, "native_vm", False):
                raise ValueError("choose one of --native, --native-vm or --vm (optionally with --limit)")
            if args.command == "test":
                summary = test_native(program, vm=args.native_vm)
                if args.json:
                    emit(dict(ok=True, passed=len(program.tests), impact=impact), compact=False)
                else:
                    print(summary)
            elif args.command == "serve":
                serve_native(program, args.handler, args.port, args.db)
            else:
                root = args.source if args.source.is_dir() else args.source.parent
                windows = args.target.startswith("windows/") if args.target else os.name == "nt"
                output = args.output or root / ("build/app.exe" if windows else "build/app")
                build_native(program, args.function, output, http=args.http, target=args.target)
                print(f"Built {output} ({args.function}, native)")
            return
        compiled = None
        if use_vm or args.command == "build":
            from ai_compiler import build, compile_program
            from vm import image
            entry = args.handler if args.command == "serve" else getattr(args, "function", None)
            data = compile_program(program, entry)
            if args.command == "build":
                root = args.source if args.source.is_dir() else args.source.parent
                output = args.output or root / "build/app.pyz"
                build(data, output)
                print(f"Built {output} ({args.function})")
                return
            compiled = image(data)
        if args.command == "check":
            if args.json:
                print(json.dumps(dict(ok=True, modules=len(project.modules), diagnostics=[])))
            else:
                print(f"{len(project.modules)} modules: syntax, types and effects OK")
        elif args.command == "test":
            count = test(program, compiled=compiled, limit=args.limit)
            if args.json:
                emit(dict(ok=True, passed=count, impact=impact), compact=False)
            else:
                print(f"{count} tests passed")
        elif args.command == "run":
            result = run(compiled or program, args.function, json.loads(args.args),
                         json.loads(args.replay), limit=args.limit)
            print(json.dumps(external(result), ensure_ascii=False, separators=(",", ":")))
        elif args.command == "serve":
            from server_host import serve
            serve(compiled or program, args.handler, args.port, args.db)
        elif args.command == "transpile":
            from transpiler import transpile
            code = transpile(program, cli=args.cli, native_int=args.native_int, http=args.http)
            if args.output:
                if args.output.resolve() in {file.resolve() for file, _ in sources}:
                    cli.error("output would overwrite a source file")
                args.output.write_text(code, encoding="utf-8")
            else:
                print(code, end="")
    except (ValueError, OSError, RecursionError, OverflowError) as exc:
        if getattr(args, "json", False):
            emit(failure(exc), compact=False)
            cli.exit(1)
        cli.exit(1, f"ai: {exc}\n")


if __name__ == "__main__":
    main()
