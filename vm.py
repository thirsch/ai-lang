"""ai-lang stack machine. The runtime depends only on the Python standard library."""

import argparse
import json
import operator
import sys
from functools import reduce
from itertools import repeat
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile

from decimal_value import Fixed
from interpreter import OPS, builtin, decode, external, run


FORMAT = 1


def type_tuple(value):
    if isinstance(value, list):
        return tuple(type_tuple(x) for x in value)
    return value


def specialize_sums(code):
    """Recognize s + (x OP value) after inlining. Preserve all jump addresses."""
    for pc, (op, kind, line) in enumerate(code):
        if op != "iter" or kind != "fold" or pc + 8 >= len(code):
            continue
        match code[pc + 1:pc + 9]:
            case [
                ("next", [end, elem, acc], _),
                ("load", lhs, _), ("load", item, _), ("load" | "const" as source, value, _),
                ("binary", "+" | "-" | "*" as symbol, _), ("binary", "+", _),
                ("collect", ["fold", slot, start], _), ("end", "fold", _),
            ] if (lhs == acc and item == elem == slot and start == pc + 1 and end == pc + 8
                  and (source == "const" or value != acc)):
                code[pc] = ("mapped_sum", (OPS[symbol], source, value, elem, end + 1), line)


def image(data, *, optimize=True):
    """Load a trusted compiler image. Preserve record field and parameter order."""
    if data["format"] != FORMAT:
        raise ValueError("unsupported ai-lang bytecode version")

    def fields(mapping):
        return {key: type_tuple(t) for key, t in mapping.items()}

    functions = {}
    for key, fn in data["functions"].items():
        code = []
        for op, arg, line in fn["code"]:
            if op == "decimal":
                op, arg = "const", Fixed(arg)
            elif op == "parse":
                arg = type_tuple(arg)
            code.append((op, arg, line))
        if optimize:
            specialize_sums(code)
        functions[key] = SimpleNamespace(
            params=fields(fn["params"]), result=type_tuple(fn["result"]),
            generics=fn.get("generics", []),
            effects=set(fn["effects"]), body=code or None, slots=fn["slots"])
    return SimpleNamespace(
        functions=functions, engine=Machine,
        records={key: fields(record) for key, record in data["records"].items()},
        unions={key: fields(union) for key, union in data["unions"].items()})


def take(stack, count):
    if not count:
        return []
    values = stack[-count:]
    del stack[-count:]
    return values


class Machine:
    """Explicit call frames and per-function operand stacks, including inside loops."""

    def __init__(self, program, port, *, limit=None):
        self.program = program
        self.port = port
        self.limit = limit

    def call(self, name, args):
        functions = self.program.functions
        frames = []
        remaining = self.limit
        fn = functions[name]
        code, pc, stack = fn.body, 0, []
        local = args + [None] * (fn.slots - len(args))
        while True:
            op, arg, line = code[pc]
            pc += 1
            if remaining is not None:
                if remaining <= 0:
                    raise ValueError(f"{name}:{line}: instruction limit exceeded")
                remaining -= 1
            if op == "const":
                stack.append(arg)
            elif op == "load":
                stack.append(local[arg])
            elif op == "store":
                local[arg] = stack.pop()
            elif op == "binary":
                right = stack.pop()
                stack[-1] = OPS[arg](stack[-1], right)
            elif op == "unary":
                stack[-1] = -stack[-1] if arg == "-" else not stack[-1]
            elif op == "jump":
                pc = arg
            elif op == "unless":
                if not stack.pop():
                    pc = arg
            elif op in ("and", "or"):
                if stack[-1] == (op == "or"):
                    pc = arg
                else:
                    stack.pop()
            elif op == "match":
                tag, payload = next(iter(stack.pop().items()))
                pc, slot = arg[tag]
                if slot is not None:
                    local[slot] = payload
            elif op == "tag":
                key, count = arg
                stack.append({key: stack.pop() if count else None})
            elif op == "list":
                stack.append(take(stack, arg))
            elif op == "dict":
                entries = take(stack, arg)
                stack.append(dict(sorted(dict(zip(entries[::2], entries[1::2])).items())))
            elif op in ("record", "update"):
                fields = dict(zip(arg, take(stack, len(arg))))
                stack.append(stack.pop() | fields if op == "update" else fields)
            elif op == "field":
                stack[-1] = stack[-1][arg]
            elif op == "parse":
                text = stack.pop()
                try:
                    stack.append({"some": decode(self.program, arg, json.loads(text))})
                except (ValueError, RecursionError):
                    stack.append({"none": None})
            elif op == "builtin":
                key, count = arg
                if key == "range" and remaining is not None:
                    remaining -= max(0, stack[-1])
                    if remaining < 0:
                        raise ValueError(f"{name}:{line}: instruction limit exceeded")
                stack.append(builtin(key, take(stack, count)))
            elif op == "port":
                key, count = arg
                try:
                    stack.append(self.port(key, take(stack, count)))
                except ValueError as exc:
                    raise ValueError(f"{name}:{line}: {exc}") from exc
            elif op in ("call", "tail"):
                key, count = arg
                values = take(stack, count)
                if op == "call":
                    frames.append((name, code, pc, local, stack))
                fn = functions[key]
                name, code, pc, stack = key, fn.body, 0, []
                local = values + [None] * (fn.slots - count)
            elif op == "range_iter":
                stack[-1] = range(stack[-1])
            elif op in ("reduce", "transform"):
                operand, items = stack.pop(), stack.pop()
                if remaining is not None:
                    size = max(items.stop, 0) if isinstance(items, range) else len(items)
                    if size > remaining:
                        raise ValueError(f"{name}:{line}: instruction limit exceeded")
                    remaining -= size
                if op == "reduce":
                    if arg == "+" and type(operand) is int:
                        result = sum(items, operand)
                    else:
                        result = reduce(OPS[arg], items, operand)
                else:
                    kind, symbol = arg
                    operation = OPS[symbol]
                    if kind == "map":
                        result = [operation(x, operand) for x in items]
                    else:
                        result = [x for x in items if operation(x, operand)]
                stack.append(result)
            elif op in ("iter", "mapped_sum"):
                if op == "mapped_sum":
                    # The normal path preserves exact per-instruction budget errors.
                    if remaining is None and type(stack[-1]) is int:
                        operation, source, value, elem, pc = arg
                        initial, items = stack.pop(), stack.pop()
                        if source == "load" and value == elem:
                            other = items
                        else:
                            other = repeat(local[value] if source == "load" else value)
                        stack.append(sum(map(operation, items, other), initial))
                        continue
                    arg = "fold"
                # Stack during a loop: [..., iterator, partial result].
                initial = stack.pop() if arg == "fold" else []
                stack.extend((iter(stack.pop()), initial))
            elif op == "next":
                end, elem, acc = arg
                item = next(stack[-2], None)  # None is not an ai-lang value.
                if item is None:
                    pc = end
                else:
                    local[elem] = item
                    if acc is not None:
                        local[acc] = stack[-1]
            elif op == "collect":
                kind, elem, start = arg
                value = stack.pop()
                if kind == "fold":
                    stack[-1] = value
                elif kind == "map":
                    stack[-1].append(value)
                elif kind == "sort":
                    stack[-1].append((value, local[elem]))
                elif value:
                    stack[-1].append(local[elem])
                pc = start
            elif op == "end":
                result = stack.pop()
                if arg == "sort":
                    result = [v for _, v in sorted(result, key=operator.itemgetter(0))]
                stack[-1] = result
            elif op in ("unwrap", "return"):
                value = stack.pop()
                if op == "unwrap":
                    tag, payload = next(iter(value.items()))
                    if tag in ("some", "ok"):
                        stack.append(payload)
                        continue
                if not frames:
                    return value
                name, code, pc, local, stack = frames.pop()
                stack.append(value)
            else:
                raise ValueError(f"{name}:{line}: unknown instruction {op}")


def execute(path, args, replay, limit=None):
    """Run the image with this VM, independent of the archive's Python launcher."""
    try:
        with ZipFile(path) as archive:
            data = json.loads(archive.read("program.json"))
        return run(image(data), data["entry"], args, replay, limit=limit)
    except (BadZipFile, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError(f"{path}: invalid ai-lang bytecode archive") from exc


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    cli = argparse.ArgumentParser(description="Run a compiled ai-lang program.")
    cli.add_argument("args", nargs="?", default="[]", help="JSON argument array")
    cli.add_argument("--replay", default="[]", help="JSON array of [port,args,reply]")
    cli.add_argument("--limit", type=int, help="maximum VM instructions")
    args = cli.parse_args()
    try:
        result = execute(sys.argv[0], json.loads(args.args), json.loads(args.replay), args.limit)
        print(json.dumps(external(result), ensure_ascii=False, separators=(",", ":")))
    except (ValueError, RecursionError, OverflowError) as exc:
        cli.error(str(exc))
