"""Ahead-of-time backend: lower checked expressions to Go statements, then link a native CLI."""

import json
import mmap
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from decimal_value import Fixed
from interpreter import cases, external


ROOT = Path(__file__).resolve().parent
SDK = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None


def go_tool():
    if SDK:
        bundled = SDK / "go/bin" / ("go.exe" if os.name == "nt" else "go")
        if bundled.is_file():
            return str(bundled)
    go = shutil.which("go") or shutil.which(str(ROOT / ".venv/bin/go"))
    return os.path.abspath(go) if go else None


def literal(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("\ufeff", "\\ufeff")


def metadata(value):
    return f"raw({literal(literal(value))})"


class IntegerLoop:
    """Speculate on int64 only for pure arithmetic that is safe to recompute."""

    def __init__(self, emitter):
        self.emitter = emitter
        self.setup = []
        self.body = []
        self.captures = {}

    def unbox(self, value, lines):
        var = self.emitter.temp()
        lines.append(f"{var}, ok := {value}.(int64); if !ok {{ return nil,false }}; _ = {var}")
        return var

    def arithmetic(self, expr, local, outer):
        op, data, args = expr.op, expr.data, expr.args
        if op == "var" and expr.inferred == "I":
            if data in local:
                return local[data]
            if outer is None or data not in outer:
                return None
            if data not in self.captures:
                self.captures[data] = self.unbox(outer[data], self.setup)
            return self.captures[data]
        if op == "literal" and type(data) is int and data < 2**63:
            return f"int64({data})"
        # Inline at most one level. Every argument and the body must pass
        # this same whitelist, even when a parameter is unused.
        if op == "call" and outer is not None and data in self.emitter.program.functions:
            fn = self.emitter.program.functions[data]
            if fn.body is None or fn.effects or any(t != "I" for t in fn.params.values()):
                return None
            values = [self.arithmetic(arg, local, outer) for arg in args]
            if None in values:
                return None
            return self.arithmetic(fn.body, dict(zip(fn.params, values)), None)
        if op != "binary" or any(a.inferred != "I" for a in args):
            return None
        left, right = (self.arithmetic(arg, local, outer) for arg in args)
        if left is None or right is None:
            return None
        if data in ("<", ">", "<=", ">=", "==", "!="):
            return f"({left} {data} {right})"
        fn = {"+": "add64", "-": "sub64", "*": "mul64"}[data]
        result = self.emitter.temp()
        self.body.append(f"{result}, ok := {fn}({left},{right}); if !ok {{ return nil,false }}; _ = {result}")
        return result

    def pipeline(self, expr, env):
        """Fuse pure integer maps and filters into a reduction, including a local binding."""
        binding = None
        if expr.op == "block" and len(expr.args) == 2 and expr.args[0].op == "bind":
            binding, expr = expr.args
        if expr.op != "fold" or expr.inferred != "I":
            return None
        source, seed, body = expr.args
        stages = []
        while True:
            if binding and source.op == "var" and source.data == binding.data:
                source, binding = binding.args[0], None
            elif source.op in ("map", "keep") and source.inferred == ("list", "I"):
                stages.append(source)
                source = source.args[0]
            else:
                break
        if binding or not stages or source.inferred != ("list", "I"):
            return None
        # A failed speculation falls back to the original expression. Require
        # side-effect-free, total inputs as well as total stage bodies.
        if source.op == "call" and source.data == "range":
            end = self.arithmetic(source.args[0], {}, env)
            if end is None or self.body:
                return None
            loop = f"for item := int64(0); item < {end}; item++ {{"
            item = "item"
        elif source.op == "var" and source.data in env:
            loop = f"for _, boxed := range {env[source.data]}.(List) {{"
            item = self.unbox("boxed", self.body)
        else:
            return None
        if seed.op not in ("var", "literal"):
            return None
        initial = self.arithmetic(seed, {}, env)
        if initial is None:
            return None
        for stage in reversed(stages):
            value = self.arithmetic(stage.args[-1], {stage.data[0]: item}, env)
            if value is None:
                return None
            if stage.op == "keep":
                self.body.append(f"if !({value}) {{ continue }}")
            else:
                item = value
        value = self.arithmetic(body, dict(zip(expr.data, ("acc", item))), env)
        if value is None:
            return None
        return "\n".join(["func() (V,bool) {", *self.setup, f"acc := {initial}", loop,
                          *self.body, f"acc = {value}", "}", "return acc,true", "}()"])

    def generate(self, expr, env, source, stream, seed, capacity):
        op, names, args = expr.op, expr.data, expr.args
        if (op == "sort" or args[0].inferred != ("list", "I")
                or op == "fold" and expr.inferred != "I"):
            return None
        if stream:
            end = self.unbox(source, self.setup)
            loop = f"for item := int64(0); item < {end}; item++ {{"
            item = "item"
        else:
            loop = f"for _, boxed := range {source}.(List) {{"
            item = self.unbox("boxed", self.body)
        local = {names[-1]: item}
        if op == "fold":
            result = local[names[0]] = self.unbox(seed, self.setup)
        else:
            result = "out"
            self.setup.append(f"out := make(List,0,{capacity})")
        value = self.arithmetic(args[-1], local, env)
        if value is None:
            return None
        if op == "fold":
            self.body.append(f"{result} = {value}")
        elif op == "map":
            self.body.append(f"out = append(out,{value})")
        else:
            self.body.append(f"if {value} {{ out = append(out,{item}) }}")
        return "\n".join(["func() (V,bool) {", *self.setup, loop, *self.body, "}",
                          f"return {result},true", "}()"])


class Emitter:
    def __init__(self, program):
        self.program = program
        self.names = {name: f"fn{i}" for i, name in enumerate(sorted(program.functions))}
        self.pending = set()
        self.lines = []
        self.counter = 0

    def temp(self):
        self.counter += 1
        return f"v{self.counter}"

    def value(self, expr):
        var = self.temp()
        self.lines.append(f"var {var} V = {expr}; _ = {var}")
        return var

    def function(self, key):
        fn = self.program.functions[key]
        self.lines.append(f"func {self.names[key]}(h *Host, args List) V {{")
        env = {param: f"args[{i}]" for i, param in enumerate(fn.params)}
        result = self.lower(fn.body, env, tail=True)
        self.lines.append(f"return {result}\n}}")

    def lower(self, expr, env, tail=False, *, fuse=True):
        op, data, args = expr.op, expr.data, expr.args
        emit = self.lines.append
        if fuse and op in ("block", "fold"):
            fast = IntegerLoop(self).pipeline(expr, env)
            if fast:
                result = self.value("nil")
                emit(f"if quick, ok := {fast}; ok {{ {result} = quick }} else {{")
                fallback = self.lower(expr, env, tail, fuse=False)
                emit(f"{result} = {fallback}\n}}")
                return result
        if op == "var":
            return env[data]
        if op == "literal":
            if isinstance(data, Fixed):
                return self.value(f"decimal({literal(str(data))})")
            if type(data) is int:
                if data < 2**63:
                    return self.value(f"int64({data})")
                return self.value(f'integer("{data}")')
            return self.value(literal(data))
        if op == "block":
            scope = env.copy()
            result = self.value("nil")
            depth = 0
            for step in args[:-1]:
                first = self.lower(step.args[0], scope)
                if step.op == "bind":
                    scope[step.data] = first
                else:
                    emit(f"if {first}.(bool) {{")
                    branch = self.lower(step.args[1], scope, tail)
                    emit(f"{result} = {branch}\n}} else {{")
                    depth += 1
            last = self.lower(args[-1], scope, tail)
            emit(f"{result} = {last}\n" + "}\n" * depth)
            return result
        if op == "match":
            source = self.lower(args[0], env)
            result = self.value("nil")
            emit(f"switch {source}.(Tag).Name {{")
            for (tag, binder), body in zip(data, args[1:]):
                emit(f"case {literal(tag)}:")
                scope = env | {binder: f"{source}.(Tag).Value"} if binder else env
                value = self.lower(body, scope, tail)
                emit(f"{result} = {value}")
            emit("}")
            return result
        if op in ("fold", "map", "keep", "sort"):
            stream = args[0].op == "call" and args[0].data == "range"
            source = self.lower(args[0].args[0] if stream else args[0], env)
            capacity = f"clamp({source}, 1<<20)" if stream else f"len({source}.(List))"
            seed = self.lower(args[1], env) if op == "fold" else None
            # Source and seed can call ports. Materialize them once outside
            # the speculative loop and reuse them on the general path.
            fast = IntegerLoop(self).generate(expr, env, source, stream, seed, capacity)
            if fast:
                final = self.value("nil")
                emit(f"if quick, ok := {fast}; ok {{ {final} = quick }} else {{")
            if op == "fold":
                result = self.value(seed)
            elif op in ("map", "keep"):
                # Keep the slice header unboxed throughout the loop.
                result = self.temp()
                emit(f"{result} := make(List,0,{capacity})")
            item = self.temp()
            if op == "sort":
                pairs = self.temp()
                emit(f"{pairs} := make([]Ranked,0,{capacity})")
            if stream:
                emit(f'for {item} := V(int64(0)); compare({item},{source})<0; '
                     f'{item}=binary("+",{item},int64(1)) {{')
            else:
                emit(f"for _, {item} := range {source}.(List) {{")
            emit(f"_ = {item}")
            scope = env | {data[-1]: item}
            if op == "fold":
                scope[data[0]] = result
            body = self.lower(args[-1], scope)
            if op == "fold":
                emit(f"{result} = {body}")
            elif op == "sort":
                emit(f"{pairs} = append({pairs}, Ranked{{{body},{item}}})")
            elif op == "keep":
                emit(f"if {body}.(bool) {{ {result} = append({result},{item}) }}")
            else:
                emit(f"{result} = append({result},{body})")
            emit("}")
            if op == "sort":
                return self.value(f"order({pairs})")
            if fast:
                emit(f"{final} = {result}\n}}")
                return final
            return result if op == "fold" else self.value(result)
        if op == "binary" and data in ("&&", "||"):
            result = self.value(self.lower(args[0], env))
            emit(f"if {'' if data == '&&' else '!'}{result}.(bool) {{")
            rhs = self.lower(args[1], env, tail)
            emit(f"{result} = {rhs}\n}}")
            return result
        # Materialize each argument once, in source order, before invoking the callee.
        values = [self.lower(child, env) for child in args]
        items = "List{" + ",".join(values) + "}"
        if op == "call":
            if data not in self.program.functions:
                return self.value(f"builtin({literal(data)},{items}...)")
            self.pending.add(data)
            if self.program.functions[data].body is None:
                return self.value(f"h.port({literal(data)},{items})")
            if tail:
                return self.value(f"Tail{{{self.names[data]},{items}}}")
            return self.value(f"finish(h,{self.names[data]}(h,{items}))")
        if op == "binary":
            return self.value(f"binary({literal(data)},{values[0]},{values[1]})")
        if op == "unary":
            return self.value(f"negate({values[0]})" if data == "-" else f"!{values[0]}.(bool)")
        if op == "list":
            return self.value(items)
        if op == "dict":
            return self.value(f"object(Object{{}},{items},false)")
        if op in ("record", "update"):
            keys = data[1] if op == "record" else data
            base = "Object{}" if op == "record" else values.pop(0) + ".(Object)"
            fields = ",".join(f"{literal(k)},{v}" for k, v in zip(keys, values))
            return self.value(f"object({base},List{{{fields}}},true)")
        if op == "field":
            return self.value(f"{values[0]}.(Object).Fields[{literal(data)}]")
        if op == "tag":
            return self.value(f"Tag{{{literal(data)},{values[0] if values else 'nil'}}}")
        if op == "unwrap":
            tag = f"{values[0]}.(Tag)"
            emit(f'if {tag}.Name=="none" || {tag}.Name=="err" {{ return {values[0]} }}')
            return self.value(f"{tag}.Value")
        if op == "parse":
            return self.value(f"parse({metadata(data)},{values[0]}.(string))")
        raise AssertionError(op)


def generate(program, entry):
    emitter = Emitter(program)
    tests = []
    if entry is None:
        tests = [external(list(row)) for row in cases(program, typed=True)]
        emitter.pending.update(row[0] for row in tests)
    elif entry not in program.functions or not program.functions[entry].body:
        raise ValueError(f"unknown function {entry}")
    elif program.functions[entry].generics:
        raise ValueError(f"{entry}: use a concrete entry point for a generic function")
    else:
        emitter.pending.add(entry)
    signatures, functions = {}, []
    while emitter.pending:
        key = min(emitter.pending)
        emitter.pending.remove(key)
        if key in signatures:
            continue
        fn = program.functions[key]
        signatures[key] = [list(fn.params.values()), fn.result]
        if fn.body is not None:
            emitter.function(key)
            functions.append(f"{literal(key)}:{emitter.names[key]}")
    records = {k: list(v.items()) for k, v in program.records.items()}
    return "\n".join([
        (ROOT / "native/runtime.go").read_text(encoding="utf-8"),
        f"const entry = {literal(entry or '')}",
        f"var records = {metadata(records)}.(Map)",
        f"var unions = {metadata(program.unions)}.(Map)",
        f"var signatures = {metadata(signatures)}.(Map)",
        f"var tests = {metadata(tests)}.(List)",
        "var functions = map[string]func(*Host,List)V{" + ",".join(functions) + "}",
        *emitter.lines,
    ])


def build_native(program, entry, output, *, http=False, target=None):
    sqlite = False
    if http:
        from server_host import handler_effects
        sqlite = bool(set(handler_effects(program, entry)) & {"server::load", "server::save"})
    link(generate(program, entry), output, http=http, sqlite=sqlite, target=target)


def build_vm(output, target=None):
    link((ROOT / "native/runtime.go").read_text(encoding="utf-8"), output, vm=True, target=target)


def link(source, output, *, http=False, sqlite=False, vm=False, target=None):
    go = go_tool()
    if not go:
        raise ValueError("native builds require Go 1.22+ on PATH")
    output = output.absolute()
    if output.suffix in (".ai", ".php", ".py", ".go", ".json", ".pyz", ".lock"):
        raise ValueError("choose a native executable output path")
    if output.is_symlink():
        raise ValueError(f"refusing to overwrite {output}")
    if output.exists():
        if not output.is_file() or not output.stat().st_size:
            raise ValueError(f"refusing to overwrite {output}")
        with output.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as binary:
            if binary[:2] not in (b"\x7fE", b"\xcf\xfa", b"MZ") or binary.find(b"ai-lang native runtime:") < 0:
                raise ValueError(f"refusing to overwrite {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        path = Path(temp)
        (path / "main.go").write_text(source, encoding="utf-8")
        env = dict(os.environ, CGO_ENABLED="0", GOENV="off", GOWORK="off", GOFLAGS="",
                   GOTOOLCHAIN="local", GOPROXY="off")
        for key in ("GOOS", "GOARCH", "GOROOT"):
            env.pop(key, None)
        if target:
            if target not in ("linux/amd64", "linux/arm64", "windows/amd64", "darwin/amd64", "darwin/arm64"):
                raise ValueError(f"unsupported target {target}")
            env["GOOS"], env["GOARCH"] = target.split("/")
        files = ["main.go"]
        options = ["-trimpath", "-ldflags=-s -w"]
        if vm:
            shutil.copyfile(ROOT / "native/vm.go", path / "vm.go")
            files.append("vm.go")
        if http:
            shutil.copyfile(ROOT / "native/http.go", path / "http.go")
            files.append("http.go")
        if sqlite:
            for name in ("sqlite.go", "go.mod", "go.sum"):
                shutil.copyfile(ROOT / "native" / name, path / name)
            files.append("sqlite.go")
            if SDK and (SDK / "vendor").is_dir():
                shutil.copytree(SDK / "vendor", path / "vendor")
                options.append("-mod=vendor")
            else:
                options.append("-mod=readonly")
                env["GOPROXY"] = os.environ.get("GOPROXY", "https://proxy.golang.org")
        result = subprocess.run([go, "build", *options, "-o", "app", *files],
                                cwd=path, env=env, text=True, capture_output=True)
        if result.returncode:
            raise ValueError("native compilation failed: " + result.stderr.strip())
        os.replace(path / "app", output)


def serve_native(program, entry, port, db):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / ("server.exe" if os.name == "nt" else "server")
        build_native(program, entry, path, http=True)
        try:
            result = subprocess.run([path, "--port", str(port), *(["--db", db] if db else [])])
            if result.returncode:
                raise ValueError("native server exited with an error")
        except KeyboardInterrupt:
            pass


def test_native(program, *, vm=False):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / ("test.exe" if os.name == "nt" else "test")
        command = [path]
        if vm:
            from ai_compiler import compile_program
            build_vm(path)
            data = compile_program(program)
            data["tests"] = [external(list(row)) for row in cases(program, typed=True)]
            archive = Path(temp) / "tests.pyz"
            with ZipFile(archive, "w") as z:
                z.writestr("program.json", json.dumps(data))
            command.append(archive)
        else:
            build_native(program, None, path)
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise ValueError(result.stderr.strip())
        return result.stdout.strip()
