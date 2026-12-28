"""Resolve the concrete syntax into a shared, qualified expression tree."""

import json
from dataclasses import dataclass

from lark import Token
from decimal_value import Fixed


class Diagnostic(ValueError):
    """Source location shared by terminal diagnostics and editor integrations."""

    def __init__(self, kind, source, at, message, symbol=None):
        filename, text = source
        line, column = at.line, at.column
        self.details = dict(kind=kind, file=str(filename), line=line, column=column,
                            message=message, symbol=symbol)
        lines = text.split("\n")
        excerpt = lines[line - 1].rstrip("\r") if 0 < line <= len(lines) else ""
        pointer = " " * len(excerpt[:column - 1].expandtabs(4)) + "^"
        context = f"{symbol}:{line}: " if symbol else ""
        super().__init__(f"{filename}:{line}:{column}: {kind}: {context}{message}\n"
                         f"  {excerpt.expandtabs(4)}\n  {pointer}")


BUILTINS = set("""
I D S B ok err some none len at div mod str range join decimal
lookup put omit keys vals set incl excl members has slice reverse replace removeAt json
""".split())


def qualified(module, ref):
    parts = ref.children
    return f"{module}::{parts[0]}" if len(parts) == 1 else "::".join(parts)


def resolve(module, ref):
    if len(ref.children) == 1 and ref.children[0] in BUILTINS:
        return str(ref.children[0])
    return qualified(module, ref)


@dataclass
class Expr:
    op: str
    data: object
    args: tuple
    line: int
    column: int
    inferred: object = None


def expression(module, tree):
    if isinstance(tree, Token):
        if tree.type == "NAME":
            return Expr("var", str(tree), (), tree.line, tree.column)
        if tree.type == "DECIMAL":
            return Expr("literal", Fixed.parse(tree), (), tree.line, tree.column)
        return Expr("literal", json.loads(tree), (), tree.line, tree.column)

    kind, c, line = str(tree.data), tree.children, tree.meta.line

    def sub(node):
        return expression(module, node)

    def make(op, data=None, nodes=()):
        return Expr(op, data, tuple(map(sub, nodes)), line, tree.meta.column)

    if kind in ("yes", "no"):
        return make("literal", kind == "yes")
    if kind in ("sum", "product", "comparison", "conjunction", "disjunction"):
        left = sub(c[0])
        for op, right in zip(c[1::2], c[2::2]):
            left = Expr("binary", str(op), (left, sub(right)), op.line, op.column)
        return left
    if kind == "unary":
        return make(kind, str(c[0]), c[1:])
    if kind == "postfix":
        left = sub(c[0])
        for suffix in c[1:]:
            if suffix.data == "update":
                keys = [str(x.children[0]) for x in suffix.children]
                values = tuple(sub(x.children[1]) for x in suffix.children)
                left = Expr("update", keys, (left, *values), suffix.meta.line, suffix.meta.column)
                continue
            field = str(suffix.children[0]) if suffix.children else None
            left = Expr("field" if field else "unwrap", field, (left,), suffix.meta.line, suffix.meta.column)
        return left
    if kind == "list_value":
        return make("list", nodes=c[0].children if c else ())
    if kind == "dict_value":
        return make("dict", nodes=[x for entry in c for x in entry.children])
    if kind == "parse_json":
        return make("parse", type_of(module, c[0]), c[1:])
    if kind == "call":
        name = resolve(module, c[0])
        op = "tag" if name in ("ok", "err", "some", "none") else "call"
        return make(op, name, c[1].children if len(c) > 1 else ())
    if kind == "construct":
        return make("tag", resolve(module, c[0]), c[1:])
    if kind == "literal_record":
        fields = [str(x.children[0]) for x in c[1:]]
        return make("record", (resolve(module, c[0]), fields), [x.children[1] for x in c[1:]])
    if kind == "match":
        patterns, bodies = [], [c[0]]
        for arm in c[1:]:
            tag, *binder, body = arm.children
            name = str(tag) if isinstance(tag, Token) else resolve(module, tag)
            patterns.append((name, str(binder[0]) if binder else None))
            bodies.append(body)
        return make(kind, patterns, bodies)
    if kind in ("map", "keep", "fold", "sort"):
        n = 2 if kind == "fold" else 1
        return make(kind, tuple(map(str, c[n:-1])), c[:n] + c[-1:])
    if kind == "bind":
        return make(kind, str(c[0]), c[1:])
    if kind in ("block", "guard"):
        return make(kind, nodes=c)
    raise AssertionError(kind)


def type_of(module, node):
    if node.data == "upper":
        return resolve(module, node)
    name = {"list_type": "list", "dict_type": "dict", "set_type": "set",
            "option": "?", "result": "!"}[node.data]
    return (name, *(type_of(module, part) for part in node.children))


@dataclass
class Function:
    params: dict
    result: object
    effects: set
    body: Expr | None
    line: int
    generics: tuple = ()


def fields(module, nodes, source):
    result = {}
    for node in nodes:
        key, value = node.children
        if key in result:
            raise Diagnostic("declaration", source, key, f"duplicate field or parameter {key}")
        result[str(key)] = type_of(module, value)
    return result


def substitute(t, bindings):
    if isinstance(t, tuple):
        return (t[0], *(substitute(child, bindings) for child in t[1:]))
    return bindings.get(t, t)


def parameters(module, node, project):
    params = []
    for token in node.children:
        param = f"{module}::{token}"
        if token in BUILTINS or param in project.symbols or param in params:
            raise Diagnostic("declaration", project.sources[module], token, f"invalid type parameter {token}")
        params.append(param)
    return tuple(params)


class Program:
    def __init__(self, project):
        self.sources = project.sources
        self.locations = {key: decl.meta for key, decl in project.symbols.items()}
        self.records = {}
        self.unions = {}
        self.tags = {}
        self.functions = {}
        self.tests = []
        self.templates = {}
        self.union_templates = set()
        self.specializations = {}
        for module, (_, decls) in project.modules.items():
            source = self.sources[module]
            for decl in decls:
                first, *rest = decl.children
                if decl.data == "record":
                    self.records[f"{module}::{first}"] = fields(module, rest, source)
                elif decl.data in ("template", "union_template"):
                    key = f"{module}::{first}"
                    params = parameters(module, rest[0], project)
                    if decl.data == "template":
                        members = fields(module, rest[1:], source)
                    else:
                        self.union_templates.add(key)
                        members = {}
                        for variant in rest[1:]:
                            tag, *payload = variant.children
                            if tag in members or tag in BUILTINS:
                                raise Diagnostic("declaration", source, tag, f"invalid variant {tag}")
                            members[str(tag)] = type_of(module, payload[0]) if payload else None
                    self.templates[key] = params, members
                elif decl.data == "specialization":
                    key = f"{module}::{first}"
                    tags = []
                    if rest[-1].data == "tags":
                        tags = [f"{module}::{t}" for t in rest.pop().children]
                    self.specializations[key] = resolve(module, rest[0]), [type_of(module, t) for t in rest[1:]], tags
                elif decl.data == "union":
                    name = f"{module}::{first}"
                    variants = self.unions[name] = {}
                    for variant in rest:
                        tag, *payload = variant.children
                        key = f"{module}::{tag}"
                        variants[key] = type_of(module, payload[0]) if payload else None
                        self.tags[key] = name
                elif decl.data == "example":
                    self.tests.append([(expression(module, s.children[0]),
                                        expression(module, s.children[1])) for s in decl.children])
                else:
                    name, *parts = first.children
                    generics = parameters(module, parts.pop(0), project) if parts[0].data == "parameters" else ()
                    params = fields(module, [n for n in parts if n.data == "field"], source)
                    result = type_of(module, parts[len(params)])
                    effects = [qualified(module, n) for n in parts[len(params)+1:]]
                    if len(set(effects)) != len(effects):
                        raise Diagnostic("effects", source, name, "duplicate effect")
                    body = expression(module, rest[0]) if rest else None
                    self.functions[f"{module}::{name}"] = Function(
                        params, result, set(effects), body, name.line, generics)

        for key, (base, args, tags) in self.specializations.items():
            if base not in self.templates:
                raise self.diagnostic("type", key, f"expected a type template, got {base}")
            params, members = self.templates[base]
            if len(args) != len(params):
                raise self.diagnostic("type", key, f"{base} expects {len(params)} type arguments")
            bindings = dict(zip(params, args))
            if base in self.union_templates:
                if len(tags) != len(members):
                    raise self.diagnostic("type", key, f"{base} expects {len(members)} variant names")
                self.unions[key] = dict(zip(tags, (substitute(t, bindings) for t in members.values())))
                self.tags.update(dict.fromkeys(tags, key))
            elif tags:
                raise self.diagnostic("type", key, "record specialization cannot declare variants")
            else:
                self.records[key] = {field: substitute(t, bindings) for field, t in members.items()}

    def diagnostic(self, kind, symbol, message, at=None):
        source = self.sources[symbol.split("::")[0]]
        return Diagnostic(kind, source, at or self.locations[symbol], message, symbol)
