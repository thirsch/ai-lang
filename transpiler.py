"""Lower checked ai-lang expressions to PHP functions, one namespace per module."""

import json
import re
from pathlib import Path

from interpreter import cases, external
from decimal_value import Fixed


def php(value):
    if isinstance(value, Fixed):
        return php(str(value))
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if value == -(2**63):
            return "PHP_INT_MIN"
        return str(value) if isinstance(external(value), int) else php(str(value))
    if isinstance(value, str):
        if any(c in value for c in "\r\n\t"):
            return json.dumps(value, ensure_ascii=False).replace("$", "\\$")
        return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
    if isinstance(value, dict):
        return "[" + ", ".join(f"{php(k)} => {php(v)}" for k, v in value.items()) + "]"
    return "[" + ", ".join(map(php, value)) + "]"


KEYWORDS = set("""
abstract and array as break callable case catch class clone const continue declare
default die do echo else elseif empty enddeclare endfor endforeach endif endswitch
endwhile enum eval exit extends final finally fn for foreach function global goto
if implements include include_once instanceof insteadof interface isset list match
namespace new or print private protected public readonly require require_once return
static switch throw trait try unset use var while xor yield true false null
""".split())


def unique(name, used, fold=False):
    candidate, n = name, 1
    while (candidate.lower() if fold else candidate) in used:
        n += 1
        candidate = f"{name}_{n}"
    used.add(candidate.lower() if fold else candidate)
    return candidate


def function_names(program):
    # PHP folds the case of both namespace and function names.
    modules, used_modules, used_functions, names = {}, set(), {}, {}
    for key, fn in program.functions.items():
        if fn.body is None:
            continue
        module, name = key.split("::")
        if module not in modules:
            modules[module] = unique(module, used_modules, fold=True)
            used_functions[module] = set()
        if name.lower() in KEYWORDS:
            name += "_"
        local = unique(name, used_functions[module], fold=True)
        names[key] = f"AiLang\\{modules[module]}\\{local}"
    return names


def must_order(expr):
    """Calls can diverge or touch ports. A later '?' can bypass earlier operands."""
    if expr.op == "call" and ("::" in expr.data or expr.data == "range"):
        return True
    return expr.op == "unwrap" or any(map(must_order, expr.args))


class Emitter:
    def __init__(self, program, native_int):
        self.program = program
        self.native = native_int
        self.names = function_names(program)
        self.helpers = set()
        self.lines = []
        self.depth = 0
        self.namespace = None

    def line(self, text):
        self.lines.append("    " * self.depth + text)

    def variable(self, hint):
        return "$" + unique(hint, self.used)

    def save(self, value, hint="value"):
        var = self.variable(hint)
        self.line(f"{var} = {value};")
        return var

    def helper(self, name, *args):
        self.helpers.add(name)
        return f"\\AiLang\\{name}({', '.join(args)})"

    def type_name(self, t):
        if t in self.generics:
            return "mixed"
        return {"S": "string", "D": "string", "B": "bool",
                "I": "int" if self.native else "int|string"}.get(t, "array")

    def function(self, key):
        fn = self.program.functions[key]
        self.generics = fn.generics
        namespace, name = self.names[key].rsplit("\\", 1)
        if namespace != self.namespace:
            self.line(f"\nnamespace {namespace};")
            self.namespace = namespace
        self.used = {"this"}
        env = {param: self.variable(param) for param in fn.params}
        params = [f"{self.type_name(t)} {env[k]}" for k, t in fn.params.items()]
        self.ports = {p: self.variable(p.split("::")[1]) for p in sorted(fn.effects)}
        params.extend(f"callable {var}" for var in self.ports.values())
        self.line(f"\nfunction {name}({', '.join(params)}): {self.type_name(fn.result)}")
        self.line("{")
        self.depth += 1
        self.write(fn.body, env)
        self.depth -= 1
        self.line("}")

    def write(self, e, env, target=None):
        """A tail guard returns directly. A nested guard only assigns its block value."""
        if e.op == "block":
            scope = env.copy()
            nested = 0
            for step in e.args[:-1]:
                if step.op == "bind":
                    dest = self.variable(step.data)
                    self.write(step.args[0], scope, dest)
                    scope[step.data] = dest
                    continue
                condition = self.expr(step.args[0], scope)
                self.line(f"if ({condition}) {{")
                self.depth += 1
                self.write(step.args[1], scope, target)
                self.depth -= 1
                if target is None:
                    self.line("}")
                else:
                    self.line("} else {")
                    self.depth += 1
                    nested += 1
            self.write(e.args[-1], scope, target)
            for _ in range(nested):
                self.depth -= 1
                self.line("}")
        elif e.op == "match":
            value = self.stable(e.args[0], env)
            self.line(f"switch (\\array_key_first({value})) {{")
            self.depth += 1
            for (tag, binder), body in zip(e.data, e.args[1:]):
                self.line(f"case {php(tag)}:")
                self.depth += 1
                scope = env.copy()
                if binder:
                    scope[binder] = self.save(f"{value}[{php(tag)}]", binder)
                self.write(body, scope, target)
                if target:
                    self.line("break;")
                self.depth -= 1
            self.depth -= 1
            self.line("}")
        else:
            value = self.expr(e, env)
            self.line(f"{target} = {value};" if target else f"return {value};")

    def stable(self, e, env):
        value = self.expr(e, env)
        if re.fullmatch(r"\$\w+", value) or e.op == "unwrap":
            return value
        hint = e.data.split("::")[-1] if e.op == "call" else "value"
        if hint in self.used:
            hint += "Result"
        return self.save(value, hint)

    def loop(self, e, env):
        op, names, args = e.op, e.data, e.args
        seq = self.expr(args[0], env)
        if op == "fold" and must_order(args[0]) and must_order(args[1]):
            seq = self.save(seq, "items")
        scope = env.copy()
        if op == "fold":
            out = self.save(self.expr(args[1], env), names[0])
            scope[names[0]] = out
        else:
            out = self.save("[]", "items")
        item = scope[names[-1]] = self.variable(names[-1])
        self.line(f"foreach ({seq} as {item}) {{")
        self.depth += 1
        if op == "keep":
            self.line(f"if ({self.expr(args[-1], scope)}) {{")
            self.depth += 1
            self.line(f"{out}[] = {item};")
            self.depth -= 1
            self.line("}")
        elif op == "sort":
            key = self.expr(args[-1], scope)
            self.line(f"{out}[] = [{key}, {item}];")
        else:
            self.write(args[-1], scope, out if op == "fold" else out + "[]")
        self.depth -= 1
        self.line("}")
        if op == "sort":
            return self.helper("ai_sort", out, php(args[-1].inferred))
        return out

    def logical(self, e, env):
        left, right = e.args
        x = self.expr(left, env)
        start = len(self.lines)
        self.depth += 1
        y = self.expr(right, env)
        self.depth -= 1
        if len(self.lines) == start:
            if left.op == "binary" and left.data == "||" and e.data == "&&":
                x = f"({x})"
            if right.op == "binary" and right.data == "||" and e.data == "&&":
                y = f"({y})"
            return f"{x} {e.data} {y}"
        # Statements on the right must only execute if the left requires them.
        branch = self.lines[start:]
        del self.lines[start:]
        out = self.save(x, "condition")
        self.line(f"if ({'!' if e.data == '||' else ''}{out}) {{")
        self.lines.extend(branch)
        self.line(f"    {out} = {y};")
        self.line("}")
        return out

    def binary(self, e, x, y):
        op = e.data
        if op == "++":
            if e.inferred == "S":
                return f"{x} . {y}"
            return f"\\array_merge({x}, {y})"
        if op in ("==", "!="):
            op += "="
        elif e.args[0].inferred == "D":
            if op == "-":
                return self.helper("decimalAdd", x, self.helper("decimalNegate", y))
            if op in ("+", "*"):
                return self.helper("decimalAdd" if op == "+" else "decimalMultiply", x, y)
            return f"{self.helper('keyCompare', php('D'), x, y)} {op} 0"
        elif not self.native:
            arithmetic = {"+": "add", "-": "subtract", "*": "multiply"}
            if op in arithmetic:
                return self.helper(arithmetic[op], x, y)
            # Decimal strings beyond int64 compare exactly against small constants,
            # but PHP can round two large, adjacent numbers to the same float.
            if not any(n.op == "literal" and abs(n.data) < 2**53 for n in e.args):
                return f"{self.helper('compare', x, y)} {op} 0"
        if e.args[0].op == "binary":
            x = f"({x})"
        if e.args[1].op == "binary":
            y = f"({y})"
        return f"{x} {op} {y}"

    def call(self, e, args):
        name = e.data
        if name in self.names:
            ns, local = self.names[name].rsplit("\\", 1)
            callee = local if ns == self.namespace else "\\" + self.names[name]
            args.extend(self.ports[k] for k in sorted(self.program.functions[name].effects))
        elif name in self.ports:
            callee = self.ports[name]
        elif name == "json":
            return self.helper("ai_json", php(e.args[0].inferred), args[0])
        elif name == "decimal":
            return f"((string) ({args[0]}) . '.0')"
        elif name == "div" and e.args[0].inferred == "D":
            return self.helper("decimalDivide", *args)
        elif name == "keys":
            return f"\\array_map('strval', \\array_keys({args[0]}))"
        elif name == "vals":
            callee = "\\array_values"
        elif name == "has":
            if e.args[0].inferred[0] == "dict":
                return f"\\array_key_exists({args[1]}, {args[0]})"
            return f"\\in_array({args[1]}, {args[0]}, true)"
        elif name == "set":
            return self.helper("ai_set", "[" + ", ".join(args) + "]", php(e.inferred[1]))
        elif name == "incl":
            return self.helper("ai_set", f"\\array_merge({args[0]}, [{args[1]}])", php(e.inferred[1]))
        elif name == "members":
            return args[0]
        elif name == "reverse":
            callee = "\\array_reverse"
        elif name == "str":
            arg = f"({args[0]})" if e.args[0].op == "binary" else args[0]
            return f"(string) {arg}"
        elif name == "len":
            if e.args[0].inferred == "S":
                return f"\\preg_match_all('/./us', {args[0]})"
            callee = "\\count"
        elif name == "join":
            callee = "\\implode"
            args.reverse()
        else:
            return self.helper("ai_" + name, *args)
        return f"{callee}({', '.join(args)})"

    def expr(self, e, env):
        op, d, a = e.op, e.data, e.args
        if op == "var":
            return env[d]
        if op == "literal" or (op == "unary" and d == "-" and a[0].op == "literal"):
            literal = d if op == "literal" else -a[0].data
            if self.native and type(literal) is int and not -(2**63) <= literal < 2**63:
                raise ValueError(f"line {e.line}: integer literal outside PHP int range")
            return php(literal)
        if op in ("block", "match"):
            out = self.variable("value")
            self.write(e, env, out)
            return out
        if op in ("map", "fold", "keep", "sort"):
            return self.loop(e, env)
        if op == "binary" and d in ("&&", "||"):
            return self.logical(e, env)
        if op == "unwrap":
            value = self.stable(a[0], env)
            tag = "some" if a[0].inferred[0] == "?" else "ok"
            access = f"{value}['{tag}']"
            self.line(f"if (!isset({access})) {{")
            self.line(f"    return {value};")
            self.line("}")
            return access

        # PHP does not guarantee general operand evaluation order. Only
        # materialize earlier calls when a later operand could be observable.
        ordered = [i for i, child in enumerate(a) if must_order(child)] if len(a) > 1 else []
        prior = set(ordered[:-1])
        args = [self.stable(child, env) if i in prior else self.expr(child, env)
                for i, child in enumerate(a)]
        if op == "binary":
            return self.binary(e, *args)
        if op == "unary":
            if e.inferred == "D":
                return self.helper("decimalNegate", args[0])
            if d == "-" and not self.native:
                return self.helper("negate", args[0])
            x = f"({args[0]})" if a[0].op in ("binary", "unary") else args[0]
            return d + x
        if op == "list":
            return "[" + ", ".join(args) + "]"
        if op == "dict":
            pairs = ", ".join(f"{k} => {v}" for k, v in zip(args[::2], args[1::2]))
            return self.helper("ai_dict", f"[{pairs}]")
        if op == "update":
            fields = ", ".join(f"{php(k)} => {v}" for k, v in zip(d, args[1:]))
            return f"\\array_replace({args[0]}, [{fields}])"
        if op == "parse":
            return self.helper("ai_parse", php(d), args[0])
        if op == "record":
            return "[" + ", ".join(f"{php(k)} => {v}" for k, v in zip(d[1], args)) + "]"
        if op == "field":
            return f"{args[0]}[{php(d)}]"
        if op == "tag":
            return f"[{php(d)} => {args[0] if args else 'null'}]"
        if op == "call":
            return self.call(e, args)
        raise AssertionError(op)


def support(needed, cli, native_int):
    """Select complete helper functions and their transitive dependencies."""
    source = Path(__file__).with_name("runtime.php").read_text(encoding="utf-8")
    library, host = source.split("// @cli\n")
    helpers = {}
    for chunk in re.split(r"(?m)(?=^function )", library)[1:]:
        name = chunk.split("(", 1)[0].split()[1]
        helpers[name] = chunk.strip()
    if native_int:
        helpers["ai_div"] = """function ai_div(int $x, int $y): array
{
    return $y === 0 ? ['none' => null] : ['some' => intdiv($x, $y)];
}"""
        helpers["ai_mod"] = """function ai_mod(int $x, int $y): array
{
    return $y === 0 ? ['none' => null] : ['some' => $x % $y];
}"""
        helpers["ai_range"] = """function ai_range(int $n): array
{
    return $n <= 0 ? [] : range(0, $n - 1);
}"""
    if cli:
        needed.update(("decode", "ai_json"))
    pending = list(needed)
    while pending:
        name = pending.pop()
        for called in re.findall(r"\b(\w+)\(", helpers[name]):
            if called in helpers and called not in needed:
                needed.add(called)
                pending.append(called)
    if not needed and not cli:
        return ""
    sections = ["namespace AiLang;"]
    if any("RuntimeException" in helpers[k] for k in needed):
        sections.append("use RuntimeException;")
    sections.extend(body for k, body in helpers.items() if k in needed)
    if cli:
        sections.append(host.strip())
    return "\n\n" + "\n\n".join(sections)


def transpile(program, *, cli=False, native_int=False, http=None):
    emitter = Emitter(program, native_int)
    for key in emitter.names:
        emitter.function(key)
    code = "<?php\ndeclare(strict_types=1);\n" + "\n".join(emitter.lines)
    code += support(emitter.helpers, cli, native_int)
    if emitter.helpers & {"decode", "wire"}:
        code += f"\n\nconst RECORDS = {php(program.records)};\nconst UNIONS = {php(program.unions)};"
    if http is not None:
        from server_host import handler_effects
        if cli:
            raise ValueError("choose either HTTP or CLI")
        effects = handler_effects(program, http)
        params = ["$request", *(php("AiLang\\_http\\" + p.split("::")[1]) for p in effects)]
        call = f"\\{emitter.names[http]}({', '.join(params)})"
        router = Path(__file__).with_name("stdlib").joinpath("http.php").read_text(encoding="utf-8")
        return code + "\n\n" + router.removeprefix("<?php\n").replace("HANDLER($request)", call)
    if not cli:
        return code + "\n"
    signatures = {k: [list(f.params.values()), f.result] for k, f in program.functions.items() if not f.generics}
    effects = {k: sorted(f.effects) for k, f in program.functions.items() if f.effects}
    constants = {"FUNCTIONS": emitter.names, "SIGNATURES": signatures,
                 "EFFECTS": effects, "TESTS": list(cases(program, typed=True))}
    code += "\n\n" + "\n".join(f"const {name} = {php(value)};" for name, value in constants.items())
    return code + """

if (PHP_SAPI === 'cli' && realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    try {
        main($argv);
    } catch (\\Throwable $e) {
        fwrite(STDERR, $e->getMessage() . PHP_EOL);
        exit(1);
    }
}
"""
