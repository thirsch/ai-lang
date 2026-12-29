"""Parametric function checking, local inference and whole-project effect checking."""

from decimal_value import Fixed
from language import substitute

NUMERIC = ("I", "D")
ORDERED = ("I", "D", "S")


class Var:
    target = None


def root(t):
    if isinstance(t, Var) and t.target is not None:
        t.target = root(t.target)
        return t.target
    return t


def occurs(var, t):
    t = root(t)
    return t is var or isinstance(t, tuple) and any(occurs(var, x) for x in t[1:])


def show(t):
    t = root(t)
    if isinstance(t, Var):
        return "_"
    if isinstance(t, str):
        return t
    if t[0] == "list":
        return f"[{show(t[1])}]"
    if t[0] in ("dict", "set"):
        return f"{t[0].title()}[{show(t[1])}]"
    return t[0].join(map(show, t[1:])) + ("?" if t[0] == "?" else "")


def valid(program, t, owner, generics=()):
    if isinstance(t, tuple):
        if t[0] == "set" and t[1] not in ORDERED:
            raise program.diagnostic("type", owner, f"invalid set element type {show(t[1])}")
        for child in t[1:]:
            valid(program, child, owner, generics)
    elif t is not None and t not in generics and t not in ("I", "D", "S", "B") and t not in program.records and t not in program.unions:
        raise program.diagnostic("type", owner, f"expected type, got {t}")


def check(program, *, body_cache=None):
    for name, (params, members) in program.templates.items():
        # Check unused templates too. Set element constraints are rechecked
        # with the concrete arguments at every specialization.
        for t in members.values():
            valid(program, substitute(t, dict.fromkeys(params, "I")), name)
    for name, (_, args, _) in program.specializations.items():
        for t in args:
            valid(program, t, name)
    for name, members in (program.records | program.unions).items():
        for t in members.values():
            valid(program, t, name)
    ports = {k for k, f in program.functions.items() if f.body is None}
    calls = {}
    for name, fn in program.functions.items():
        for t in [*fn.params.values(), fn.result]:
            valid(program, t, name, fn.generics)
        if fn.effects - ports:
            raise program.diagnostic("effects", name, f"expected ports, got {sorted(fn.effects - ports)}")
        if fn.body is not None:
            if body_cache is not None and name in body_cache:
                fn.body, calls[name] = body_cache[name]
                continue
            checker = Checker(program, name)
            checker.expect(fn.body, fn.params, fn.result)
            checker.finish()
            calls[name] = checker.calls
            if body_cache is not None:
                body_cache[name] = fn.body, checker.calls

    # Compute the least fixed point, independent of declared effects, even in cycles.
    effects = {k: targets & ports for k, targets in calls.items()}
    changed = True
    while changed:
        changed = False
        for name, targets in calls.items():
            before = len(effects[name])
            for target in targets - ports:
                effects[name].update(effects[target])
            changed |= before != len(effects[name])
    for name, actual in effects.items():
        fn = program.functions[name]
        if fn.effects != actual:
            raise program.diagnostic("effects", name, f"declared ports {sorted(fn.effects)}, "
                                     f"required {sorted(actual)}")

    for samples in program.tests:
        checker = Checker(program, samples[0][0].data)
        for index, (call, expected) in enumerate(samples):
            if index and call.data not in ports:
                checker.fail(call, "expected port in replay")
            for value in (*call.args, expected):
                checker.closed(value)
            checker.expect(expected, {}, checker.infer(call, {}))
        checker.finish()
    program.calls = calls
    return program


class Checker:
    def __init__(self, program, name):
        self.p = program
        self.name = name
        self.result = program.functions[name].result
        self.variables = []
        self.expressions = []
        self.fields = []
        self.constraints = []
        self.serialized = []
        self.calls = set()

    def fail(self, e, message):
        raise self.p.diagnostic("type", self.name, message, e)

    def fresh(self, e):
        var = Var()
        self.variables.append((var, e))
        return var

    def unify(self, e, a, b):
        a, b = root(a), root(b)
        if a == b:
            return
        if isinstance(b, Var):
            a, b = b, a
        if isinstance(a, Var):
            if occurs(a, b):
                self.fail(e, "infinite type")
            a.target = b
        elif isinstance(a, tuple) and isinstance(b, tuple) and a[0] == b[0]:
            for x, y in zip(a[1:], b[1:]):
                self.unify(e, x, y)
        else:
            self.fail(e, f"incompatible types {show(a)} and {show(b)}")

    def finish(self):
        # A later use may determine a record receiver or a container type.
        # A None key represents a membership constraint rather than a field.
        while self.fields:
            pending, self.fields = self.fields, []
            for e, receiver, key, out in pending:
                t = root(receiver)
                if isinstance(t, Var):
                    self.fields.append((e, receiver, key, out))
                elif key is None:
                    if not isinstance(t, tuple) or t[0] not in ("dict", "list", "set"):
                        self.fail(e, "has requires a dictionary, list or set")
                    self.unify(e, out, "S" if t[0] == "dict" else t[1])
                elif key not in self.p.records.get(t, {}):
                    self.fail(e, f"{show(t)} has no field {key}")
                else:
                    self.unify(e, out, self.p.records[t][key])
            if len(self.fields) == len(pending):
                self.fail(pending[0][0], "undetermined record or collection type")
        for e, t, allowed in self.constraints:
            t = root(t)
            if (t[0] if isinstance(t, tuple) else t) not in allowed:
                self.fail(e, f"expected {' or '.join(allowed)}, got {show(t)}")
        for v, e in self.variables:
            if isinstance(root(v), Var):
                self.fail(e, "undetermined type")
        for expr, t in self.expressions:
            expr.inferred = resolved(t)
        for arg in self.serialized:
            valid(self.p, arg.inferred, self.name)

    def closed(self, e):
        if e.op == "unary" and e.data == "-" and e.args[0].op == "literal" and type(e.args[0].data) in (int, Fixed):
            return
        if e.op not in ("literal", "list", "dict", "record", "tag") and not (e.op == "call" and e.data == "set"):
            self.fail(e, "test values must be closed data")
        for arg in e.args:
            self.closed(arg)

    def expect(self, e, env, t):
        self.unify(e, self.infer(e, env), t)

    def arguments(self, e, env, types):
        if len(e.args) != len(types):
            self.fail(e, f"{e.data}: expected {len(types)} arguments, got {len(e.args)}")
        for arg, t in zip(e.args, types):
            self.expect(arg, env, t)

    def bind(self, e, env, name, t):
        if name in env:
            self.fail(e, f"shadowing {name}")
        env[name] = t

    def variant(self, e, name):
        if name in ("some", "none"):
            t = self.fresh(e)
            return ("?", t), {"some": t, "none": None}
        if name in ("ok", "err"):
            t, u = self.fresh(e), self.fresh(e)
            return ("!", t, u), {"ok": t, "err": u}
        if name not in self.p.tags:
            self.fail(e, f"unknown variant {name}")
        t = self.p.tags[name]
        return t, self.p.unions[t]

    def infer(self, e, env):
        t = self._infer(e, env)
        self.expressions.append((e, t))
        return t

    def _infer(self, e, env):
        op, d, a = e.op, e.data, e.args
        if op == "literal":
            return {bool: "B", int: "I", str: "S", Fixed: "D"}[type(d)]
        if op == "var":
            if d not in env:
                self.fail(e, f"unbound variable {d}")
            return env[d]
        if op == "list":
            t = self.fresh(e)
            for item in a:
                self.expect(item, env, t)
            return ("list", t)
        if op == "dict":
            t = self.fresh(e)
            for key, value in zip(a[::2], a[1::2]):
                self.expect(key, env, "S")
                self.expect(value, env, t)
            return ("dict", t)
        if op == "parse":
            valid(self.p, d, self.name)
            self.expect(a[0], env, "S")
            return ("?", d)
        if op == "tag":
            result, variants = self.variant(e, d)
            payload = variants[d]
            self.arguments(e, env, [] if payload is None else [payload])
            return result
        if op == "record":
            name, keys = d
            fields = self.p.records.get(name)
            if fields is None or list(fields) != keys:
                self.fail(e, f"invalid record or field order for {name}")
            self.arguments(e, env, fields.values())
            return name
        if op == "field":
            t = self.fresh(e)
            self.fields.append((e, self.infer(a[0], env), d, t))
            return t
        if op == "update":
            if len(set(d)) != len(d):
                self.fail(e, "duplicate update field")
            t = self.infer(a[0], env)
            for name, value in zip(d, a[1:]):
                self.fields.append((e, t, name, self.infer(value, env)))
            return t
        if op == "call":
            if d in self.p.functions:
                self.calls.add(d)
                fn = self.p.functions[d]
                if fn.generics:
                    bindings = {name: self.fresh(e) for name in fn.generics}
                    self.arguments(e, env, [substitute(t, bindings) for t in fn.params.values()])
                    return substitute(fn.result, bindings)
                self.arguments(e, env, fn.params.values())
                return fn.result
            if d in ("len", "slice", "str", "json", "div"):
                t = self.fresh(e)
                params = {"slice": [t, "I", "I"], "div": [t, t]}.get(d, [t])
                self.arguments(e, env, params)
                if d == "json":
                    self.serialized.append(a[0])
                else:
                    kinds = {"len": ("S", "list", "dict", "set"), "slice": ("S", "list")}
                    self.constraints.append((e, t, kinds.get(d, NUMERIC)))
                return {"len": "I", "slice": t, "str": "S", "json": "S", "div": ("?", t)}[d]
            if d == "has":
                t, item = self.fresh(e), self.fresh(e)
                self.arguments(e, env, [t, item])
                self.fields.append((e, t, None, item))
                return "B"
            if d in ("lookup", "put", "omit", "keys", "vals", "set", "incl", "excl",
                     "members", "reverse", "replace", "removeAt"):
                t = self.fresh(e)
                mapping, group, seq = ("dict", t), ("set", t), ("list", t)
                if d in ("set", "incl", "excl", "members"):
                    self.constraints.append((e, t, ORDERED))
                params, output = {
                    "lookup": ([mapping, "S"], ("?", t)), "put": ([mapping, "S", t], mapping),
                    "omit": ([mapping, "S"], mapping), "keys": ([mapping], ("list", "S")),
                    "vals": ([mapping], seq), "set": ([t] * len(a), group),
                    "incl": ([group, t], group), "excl": ([group, t], group),
                    "members": ([group], seq), "reverse": ([seq], seq),
                    "replace": ([seq, "I", t], ("?", seq)), "removeAt": ([seq, "I"], ("?", seq)),
                }[d]
                self.arguments(e, env, params)
                return output
            if d == "at":
                t = self.fresh(e)
                self.arguments(e, env, [("list", t), "I"])
                return ("?", t)
            params, result = {
                "range": (["I"], ("list", "I")), "decimal": (["I"], "D"),
                "join": ([("list", "S"), "S"], "S"),
                "mod": (["I", "I"], ("?", "I")),
            }[d]
            self.arguments(e, env, params)
            return result
        if op == "unwrap":
            if not isinstance(self.result, tuple) or self.result[0] not in ("?", "!"):
                self.fail(e, "? requires an option or result return type")
            t = self.fresh(e)
            self.expect(a[0], env, (self.result[0], t, *self.result[2:]))
            return t
        if op == "unary":
            t = self.infer(a[0], env)
            self.constraints.append((e, t, ("B",) if d == "!" else NUMERIC))
            return t
        if op == "binary":
            t = self.infer(a[0], env)
            self.expect(a[1], env, t)
            if d == "++":
                self.constraints.append((e, t, ("S", "list")))
                return t
            if d in ("||", "&&"):
                self.unify(e, t, "B")
            elif d not in ("==", "!="):
                self.constraints.append((e, t, NUMERIC))
            return t if d in ("+", "-", "*") else "B"
        if op == "block":
            scope = env.copy()
            result = self.fresh(e)
            for step in a[:-1]:
                if step.op == "bind":
                    self.bind(step, scope, step.data, self.infer(step.args[0], scope))
                else:
                    self.expect(step.args[0], scope, "B")
                    self.expect(step.args[1], scope, result)
            self.expect(a[-1], scope, result)
            return result
        if op == "match":
            t, variants = self.variant(e, d[0][0])
            self.expect(a[0], env, t)
            if len(d) != len(variants) or {k for k, _ in d} != set(variants):
                self.fail(e, f"case must cover exactly {list(variants)}")
            result = self.fresh(e)
            for (tag, binder), body in zip(d, a[1:]):
                scope = env.copy()
                if (binder is None) != (variants[tag] is None):
                    self.fail(body, f"invalid pattern for {tag}")
                if binder:
                    self.bind(body, scope, binder, variants[tag])
                self.expect(body, scope, result)
            return result
        if op in ("map", "keep", "fold", "sort"):
            elem = self.fresh(e)
            self.expect(a[0], env, ("list", elem))
            scope = env.copy()
            if op == "fold":
                acc = self.infer(a[1], env)
                self.bind(e, scope, d[0], acc)
            self.bind(e, scope, d[-1], elem)
            if op == "map":
                return ("list", self.infer(a[-1], scope))
            if op == "sort":
                self.constraints.append((e, self.infer(a[-1], scope), ORDERED))
                return ("list", elem)
            self.expect(a[-1], scope, acc if op == "fold" else "B")
            return acc if op == "fold" else ("list", elem)
        raise AssertionError(op)


def resolved(t):
    """Freeze inferred types for code generation after all constraints are solved."""
    t = root(t)
    if isinstance(t, tuple):
        return (t[0], *(resolved(x) for x in t[1:]))
    return t
