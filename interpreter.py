"""Interpreter, typed host boundary and deterministic port replay."""

import json
import operator
import re
from collections import deque
from decimal_value import Fixed, SCALE, trunc


def external(value):
    """Keep JSON interoperable with 64-bit PHP, even for large integers."""
    if type(value) is int and not -(2**63) <= value < 2**63:
        return str(value)
    if isinstance(value, Fixed):
        return str(value)
    if isinstance(value, list):
        return [external(v) for v in value]
    if isinstance(value, dict):
        return {k: external(v) for k, v in value.items()}
    return value


def decode(p, t, value):
    if t == "I":
        if type(value) is int:
            return value
        if isinstance(value, str) and re.fullmatch(r"0|-?[1-9][0-9]*", value):
            return int(value)
    elif t == "D":
        return value if isinstance(value, Fixed) else Fixed.parse(value)
    elif t == "S" and isinstance(value, str):
        value.encode("utf-8")
        return value
    elif t == "B" and type(value) is bool:
        return value
    elif isinstance(t, tuple) and t[0] in ("list", "set") and isinstance(value, list):
        items = [decode(p, t[1], v) for v in value]
        return sorted(set(items)) if t[0] == "set" else items
    elif isinstance(t, tuple) and t[0] == "dict" and isinstance(value, dict):
        return {decode(p, "S", k): decode(p, t[1], v) for k, v in sorted(value.items())}
    elif isinstance(value, dict):
        if t in p.records:
            fields = p.records[t]
            if fields.keys() == value.keys():
                return {k: decode(p, ty, value[k]) for k, ty in fields.items()}
        elif len(value) == 1:
            tag, data = next(iter(value.items()))
            if isinstance(t, tuple) and t[0] == "?":
                members = {"some": t[1], "none": None}
            elif isinstance(t, tuple) and t[0] == "!":
                members = {"ok": t[1], "err": t[2]}
            else:
                members = p.unions.get(t, {})
            if tag in members:
                ty = members[tag]
                if ty is not None:
                    return {tag: decode(p, ty, data)}
                if data is None:
                    return value
    raise ValueError(f"invalid value for {t}: {value!r}")


def arguments(p, name, args, types=None):
    if types is None:
        if p.functions[name].generics:
            raise ValueError(f"{name}: use a concrete entry point for a generic function")
        types = p.functions[name].params.values()
    if not isinstance(args, list) or len(args) != len(types):
        raise ValueError(f"{name}: expected an array of {len(types)} arguments")
    return [decode(p, t, v) for t, v in zip(types, args)]


class Replay:
    def __init__(self, p, steps):
        self.pending = deque()
        if not isinstance(steps, list):
            raise ValueError("expected an array of replay steps")
        for step in steps:
            if not isinstance(step, list) or len(step) != 3:
                raise ValueError("expected [port, args, reply]")
            name, args, reply = step
            if not isinstance(name, str) or name not in p.functions or p.functions[name].body:
                raise ValueError(f"unknown port {name}")
            self.pending.append((name, arguments(p, name, args),
                                 decode(p, p.functions[name].result, reply)))

    def __call__(self, name, args):
        if not self.pending or self.pending[0][:2] != (name, args):
            raise ValueError(f"unexpected port call {name}{args!r}")
        return self.pending.popleft()[2]

    def finish(self):
        if self.pending:
            raise ValueError(f"unused replay step {self.pending[0][0]}")


class Propagate(Exception):
    """Return a failed option/result through nested expressions."""


def builtin(name, args):
    if name == "set":
        return sorted(set(args))
    x = args[0]
    if name == "json":
        return json.dumps(external(x), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if name == "decimal":
        return Fixed(x * SCALE)
    if name == "keys":
        return list(x)
    if name == "vals":
        return list(x.values())
    if name == "members":
        return x
    if name == "reverse":
        return x[::-1]
    if name == "str":
        return str(x)
    if name == "len":
        return len(x)
    if name == "range":
        return list(range(x))
    y = args[1]
    if name == "has":
        return y in x
    if name == "incl":
        return sorted(set(x) | {y})
    if name == "excl":
        return [v for v in x if v != y]
    if name == "lookup":
        return {"some": x[y]} if y in x else {"none": None}
    if name == "put":
        return dict(sorted((x | {y: args[2]}).items()))
    if name == "omit":
        return {k: v for k, v in x.items() if k != y}
    if name == "slice":
        start = max(0, y)
        return x[start:start + max(0, args[2])]
    if name in ("replace", "removeAt"):
        if not 0 <= y < len(x):
            return {"none": None}
        return {"some": x[:y] + args[2:] + x[y+1:]}
    if name == "join":
        return y.join(x)
    if name == "at":
        return {"some": x[y]} if 0 <= y < len(x) else {"none": None}
    if name in ("div", "mod"):
        if isinstance(x, Fixed):
            return {"some": Fixed(trunc(x.units * SCALE, y.units))} if y.units else {"none": None}
        if y == 0:
            return {"none": None}
        q = trunc(x, y)
        return {"some": q if name == "div" else x - q * y}
    raise AssertionError(name)


OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "++": operator.add,
       "==": operator.eq, "!=": operator.ne, "<": operator.lt, ">": operator.gt,
       "<=": operator.le, ">=": operator.ge}


class Interpreter:
    def __init__(self, program, port):
        self.program = program
        self.port = port

    def call(self, name, args):
        fn = self.program.functions.get(name)
        if fn is None:
            return builtin(name, args)
        if fn.body is None:
            return self.port(name, args)
        try:
            return self.eval(fn.body, dict(zip(fn.params, args)))
        except Propagate as early:
            return early.args[0]

    def eval(self, e, env):
        op, d, a = e.op, e.data, e.args
        if op == "literal":
            return d
        if op == "var":
            return env[d]
        if op == "block":
            scope = env.copy()
            for step in a[:-1]:
                first = self.eval(step.args[0], scope)
                if step.op == "bind":
                    scope[step.data] = first
                elif first:
                    return self.eval(step.args[1], scope)
            return self.eval(a[-1], scope)
        if op == "match":
            tag, payload = next(iter(self.eval(a[0], env).items()))
            for (key, binder), body in zip(d, a[1:]):
                if key == tag:
                    return self.eval(body, env | {binder: payload} if binder else env)
        if op in ("map", "keep", "fold", "sort"):
            xs = self.eval(a[0], env)
            result = self.eval(a[1], env) if op == "fold" else []
            scope = env.copy()
            for x in xs:
                scope[d[-1]] = x
                if op == "fold":
                    scope[d[0]] = result
                    result = self.eval(a[-1], scope)
                elif op == "map":
                    result.append(self.eval(a[-1], scope))
                elif op == "sort":
                    result.append((self.eval(a[-1], scope), x))
                elif self.eval(a[-1], scope):
                    result.append(x)
            if op == "sort":
                return [v for _, v in sorted(result, key=operator.itemgetter(0))]
            return result
        if op == "binary":
            left = self.eval(a[0], env)
            if d == "&&":
                return left and self.eval(a[1], env)
            if d == "||":
                return left or self.eval(a[1], env)
            return OPS[d](left, self.eval(a[1], env))

        args = [self.eval(child, env) for child in a]
        if op == "call":
            return self.call(d, args)
        if op == "unary":
            return -args[0] if d == "-" else not args[0]
        if op == "list":
            return args
        if op == "dict":
            return dict(sorted(dict(zip(args[::2], args[1::2])).items()))
        if op == "update":
            return args[0] | dict(zip(d, args[1:]))
        if op == "parse":
            try:
                return {"some": decode(self.program, d, json.loads(args[0]))}
            except (ValueError, RecursionError):
                return {"none": None}
        if op == "record":
            return dict(zip(d[1], args))
        if op == "field":
            return args[0][d]
        if op == "tag":
            return {d: args[0] if args else None}
        if op == "unwrap":
            tag, payload = next(iter(args[0].items()))
            if tag in ("none", "err"):
                raise Propagate(args[0])
            return payload
        raise AssertionError(op)


def run(program, name, args, steps=None, ports=None, *, limit=None, _test_types=None):
    if name not in program.functions or not program.functions[name].body:
        raise ValueError(f"unknown function {name}")
    replay = Replay(program, [] if steps is None else steps)

    def host(key, values):
        if ports is None:
            return replay(key, values)
        if key not in ports:
            raise ValueError(f"missing port {key}")
        return decode(program, program.functions[key].result, ports[key](*values))

    engine = getattr(program, "engine", Interpreter)
    if limit is not None and engine is Interpreter:
        raise ValueError("instruction limits require a compiled program")
    if limit is not None and limit < 1:
        raise ValueError("instruction limit must be positive")
    options = {} if limit is None else {"limit": limit}
    result = engine(program, host, **options).call(name, arguments(program, name, args, _test_types))
    replay.finish()
    return result


def cases(program, *, typed=False):
    # The checker restricts these trees to data constructors, never calls.
    literals = Interpreter(program, None)
    for samples in program.tests:
        rows = [[call.data, [literals.eval(x, {}) for x in call.args], literals.eval(value, {})]
                for call, value in samples]
        call = samples[0][0]
        row = (*rows[0], rows[1:], call.line)
        yield (*row, [[arg.inferred for arg in call.args], call.inferred]) if typed else row


class TestFailure(ValueError):
    def __init__(self, name, line, message, **data):
        super().__init__(f"{name}:{line}: {message}")
        self.details = dict(kind="test", symbol=name, line=line, message=message, **data)


def test(program, *, compiled=None, limit=None):
    count = 0
    for name, args, expected, steps, line, signature in cases(program, typed=True):
        try:
            actual = run(compiled if compiled is not None else program, name, args, steps,
                         limit=limit, _test_types=signature[0] if program.functions[name].generics else None)
        except ValueError as exc:
            raise TestFailure(name, line, str(exc)) from exc
        if actual != expected:
            raise TestFailure(name, line, f"expected {expected!r}, got {actual!r}",
                              expected=external(expected), actual=external(actual))
        count += 1
    return count
