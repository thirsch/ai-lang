"""Lower checked ai-lang expressions to stack instructions and package an entry point."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from decimal_value import Fixed
from vm import FORMAT


class Compiler:
    def __init__(self, program, params):
        self.functions = program.functions
        self.params = {key: i for i, key in enumerate(params)}
        self.slots = len(params)
        self.code = []
        self.dependencies = set()

    def slot(self):
        self.slots += 1
        return self.slots - 1

    def emit(self, op, arg, line):
        self.code.append([op, arg, line])
        return len(self.code) - 1

    def patch(self, position):
        self.code[position][1] = len(self.code)

    def inline(self, fn, line):
        # Arguments are already on the stack, in order. Only replace calls that
        # consume them exactly once in this order, without introducing branches.
        body = fn.body
        if body.op not in ("field", "unary", "binary") or body.data in ("&&", "||"):
            return False
        args = body.args
        literal = args[-1] if args[-1].op == "literal" else None
        inputs = args[:-1] if literal else args
        if any(arg.op != "var" for arg in inputs) or [arg.data for arg in inputs] != list(fn.params):
            return False
        if literal:
            self.lower(literal, {})
        self.emit(body.op, body.data, line)
        return True

    def loop(self, expr, env):
        op, names, args, line = expr.op, expr.data, expr.args, expr.line
        source, body = args[0], args[-1]
        if source.op == "call" and source.data == "range":
            # Only a loop consumes this range; no list escapes to user code.
            self.lower(source.args[0], env)
            self.emit("range_iter", None, source.line)
        else:
            self.lower(source, env)
        if op == "fold":
            self.lower(args[1], env)

        # Specialize pure binary bodies only. Never hoist a call, guard or unwrap.
        if body.op == "binary" and body.data not in ("&&", "||"):
            lhs, rhs = body.args
            if (op == "fold" and lhs.op == rhs.op == "var"
                    and (lhs.data, rhs.data) == names):
                self.emit("reduce", body.data, line)
                return
            if (op in ("map", "keep") and lhs.op == "var" and lhs.data == names[0]
                    and (rhs.op == "literal" or rhs.op == "var" and rhs.data in env)):
                self.lower(rhs, env)
                self.emit("transform", [op, body.data], line)
                return

        scope = env.copy()
        elem = scope[names[-1]] = self.slot()
        acc = None
        if op == "fold":
            acc = scope[names[0]] = self.slot()
        self.emit("iter", op, line)
        loop = [None, elem, acc]
        start = self.emit("next", loop, line)
        self.lower(body, scope)
        self.emit("collect", [op, elem, start], line)
        loop[0] = len(self.code)
        self.emit("end", op, line)

    def lower(self, expr, env, tail=False):
        op, data, args, line = expr.op, expr.data, expr.args, expr.line
        if op == "literal":
            if isinstance(data, Fixed):
                self.emit("decimal", data.units, line)
            else:
                self.emit("const", data, line)
        elif op == "var":
            self.emit("load", env[data], line)
        elif op == "block":
            scope = env.copy()
            exits = []
            for step in args[:-1]:
                self.lower(step.args[0], scope)
                if step.op == "bind":
                    scope[step.data] = self.slot()
                    self.emit("store", scope[step.data], step.line)
                else:
                    skip = self.emit("unless", None, step.line)
                    self.lower(step.args[1], scope, tail)
                    exits.append(self.emit("jump", None, step.line))
                    self.patch(skip)
            self.lower(args[-1], scope, tail)
            for position in exits:
                self.patch(position)
        elif op == "match":
            self.lower(args[0], env)
            arms, exits = {}, []
            self.emit("match", arms, line)
            for (tag, binder), body in zip(data, args[1:]):
                scope = env.copy()
                slot = None
                if binder:
                    slot = scope[binder] = self.slot()
                arms[tag] = [len(self.code), slot]
                self.lower(body, scope, tail)
                exits.append(self.emit("jump", None, body.line))
            for position in exits:
                self.patch(position)
        elif op in ("fold", "map", "keep", "sort"):
            self.loop(expr, env)
        elif op == "binary" and data in ("&&", "||"):
            self.lower(args[0], env)
            skip = self.emit("and" if data == "&&" else "or", None, line)
            self.lower(args[1], env, tail)
            self.patch(skip)
        else:
            for child in args:
                self.lower(child, env)
            if op == "call":
                if data in self.functions:
                    fn = self.functions[data]
                    if fn.body is None:
                        op = "port"
                    elif self.inline(fn, line):
                        return
                    elif tail:
                        op = "tail"
                    self.dependencies.add(data)
                else:
                    op = "builtin"
                data = [data, len(args)]
            elif op == "record":
                data = data[1]
            elif op in ("list", "dict"):
                data = len(args)
            elif op == "tag":
                data = [data, len(args)]
            elif op not in ("field", "update", "unwrap", "parse", "binary", "unary"):
                raise AssertionError(op)
            self.emit(op, data, line)


def compile_program(program, entry=None, *, cache=None):
    """Build the reachable call graph, or all functions for a VM test run."""
    if entry is not None and (entry not in program.functions or not program.functions[entry].body):
        raise ValueError(f"unknown function {entry}")
    if entry and program.functions[entry].generics:
        raise ValueError(f"{entry}: use a concrete entry point for a generic function")
    functions = {}
    if cache is not None:
        if entry is not None:
            raise ValueError("incremental compilation requires a whole program")
        for key in cache.keys() - program.functions.keys():
            del cache[key]
    pending = [entry] if entry is not None else sorted(program.functions)
    while pending:
        key = pending.pop()
        if key in functions:
            continue
        fn = program.functions[key]
        if cache is not None and fn.body is not None:
            # The editor retains body identity only under identical interfaces.
            # A direct callee can be inlined even when the caller did not change.
            inputs = (fn.body, *(program.functions[k].body for k in sorted(program.calls[key])))
            previous = cache.get(key)
            if previous and len(inputs) == len(previous[0]) and all(
                    a is b for a, b in zip(inputs, previous[0])):
                functions[key] = previous[1]
                continue
        compiler = Compiler(program, fn.params)
        if fn.body is not None:
            compiler.lower(fn.body, compiler.params, tail=True)
            compiler.emit("return", None, fn.line)
            pending.extend(sorted(compiler.dependencies))
        functions[key] = dict(params=fn.params, result=fn.result, effects=sorted(fn.effects),
                              slots=compiler.slots, code=compiler.code, generics=fn.generics)
        if cache is not None and fn.body is not None:
            cache[key] = inputs, functions[key]
    return dict(format=FORMAT, entry=entry, functions=functions,
                records=program.records, unions=program.unions)


def build(data, path):
    """Write a reproducible Python zip application, replacing only complete builds."""
    if path.suffix != ".pyz":
        raise ValueError("build output must end in .pyz")
    root = Path(__file__).resolve().parent
    content = {
        "__main__.py": b"from vm import main\nmain()\n",
        "program.json": json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
    }
    for name in ("vm.py", "interpreter.py", "decimal_value.py", "LICENSE"):
        content[name] = (root / name).read_bytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
    try:
        with temp.open("wb") as stream:
            stream.write(b"#!/usr/bin/env python3\n")
            with ZipFile(stream, "w") as archive:
                for name, body in content.items():
                    entry = ZipInfo(name)
                    entry.create_system = 3
                    archive.writestr(entry, body, compress_type=ZIP_DEFLATED)
        temp.chmod(0o755)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
