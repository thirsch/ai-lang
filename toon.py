"""TOON 4.4 encoding and a reader for ai-lang's canonical comma-delimited output."""
from decimal import Decimal
import json
import math
import re


_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*")
_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
_SPECIAL = re.compile(r'[:"\\\[\]{}\x00-\x1f]')
_ESCAPES = {'"': '\\"', '\\': '\\\\', '\n': '\\n', '\r': '\\r', '\t': '\\t'}


def _quote(text):
    def escape(match):
        c = match[0]
        return _ESCAPES.get(c, f"\\u{ord(c):04x}")
    return '"' + re.sub(r'["\\\x00-\x1f]', escape, text) + '"'


def _key(text):
    return text if _NAME.fullmatch(text) else _quote(text)


def _primitive(value):
    return not isinstance(value, (dict, list, tuple))


def _schema(rows):
    """Return a tree in first-row order, or None for a non-tabular collection."""
    first = rows[0]
    if not isinstance(first, dict) or not first or any(
            not isinstance(row, dict) or row.keys() != first.keys() for row in rows):
        return None
    fields = {}
    for key in first:
        column = [row[key] for row in rows]
        if all(map(_primitive, column)):
            fields[key] = None
        else:
            fields[key] = _schema(column)
            if not fields[key]:
                return None
    return fields


def _leaves(row, fields):
    for key, nested in fields.items():
        if nested:
            yield from _leaves(row[key], nested)
        else:
            yield row[key]


def dumps(value, *, delimiter=",", indent=2):
    if delimiter not in (",", "\t", "|") or indent < 1:
        raise ValueError("invalid TOON delimiter or indentation")
    suffix = "" if delimiter == "," else delimiter
    step = " " * indent

    def scalar(v, root=False):
        if isinstance(v, str):
            if (v in ("", "true", "false", "null") or v.startswith(("-", "#", " "))
                    or v.endswith(" ") or delimiter in v or _SPECIAL.search(v)
                    or _NUMBER.fullmatch(v) or root and v.startswith("\ufeff")):
                return _quote(v)
            return v
        if isinstance(v, float):
            if not math.isfinite(v):
                return "null"
            if v.is_integer():
                return str(int(Decimal(str(v))))
            return format(Decimal(str(v)), "f")
        return json.dumps(v)

    def header(fields):
        return "{" + delimiter.join(_key(k) + (header(sub) if sub else "")
                                     for k, sub in fields.items()) + "}"

    def block(v, pad="", key="", item=False):
        if _primitive(v):
            yield pad + (key + ": " if key else "") + scalar(v, not key and not item)
            return
        obj = isinstance(v, dict)
        rows = list(v.values()) if obj else v
        if not obj and not rows and not item:
            yield pad + (key + ": " if key else "") + "[]"
            return
        fields = _schema(rows) if not item and len(rows) >= (2 if obj else 1) else None
        prefix = pad + key + f"[{len(rows)}{':' if obj else ''}{suffix}]"
        if fields:
            yield prefix + header(fields) + ":"
            for name, row in (v.items() if obj else enumerate(rows)):
                cells = delimiter.join(map(scalar, _leaves(row, fields)))
                yield pad + step + (_key(name) + ": " if obj else "") + cells
        elif obj:
            if key:
                yield pad + key + ":"
                pad += step
            for name, child in v.items():
                yield from block(child, pad, _key(name))
        elif all(map(_primitive, rows)):
            yield prefix + ":" + (" " + delimiter.join(map(scalar, rows)) if rows else "")
        else:
            yield prefix + ":"
            for row in rows:
                # The first field on a hyphen line belongs one level below the item.
                base = pad + step + (step if isinstance(row, dict) else "")
                lines = block(row, base, item=True)
                first = next(lines, None)
                yield pad + step + "-" + (" " + first[len(base):] if first else "")
                yield from lines

    text = "\n".join(block(value))
    text.encode("utf-8")  # Reject unpaired surrogates, including in keys.
    return text


def _parts(text, separator):
    """Split outside quoted spans and nested field groups."""
    start = depth = 0
    quoted = escaped = False
    for i, c in enumerate(text):
        if escaped:
            escaped = False
        elif quoted and c == "\\":
            escaped = True
        elif c == '"':
            quoted = not quoted
        elif not quoted:
            if c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            elif c == separator and not depth:
                yield text[start:i]
                start = i + 1
    yield text[start:]


def _scalar(text):
    if text.startswith('"') or text in ("true", "false", "null", "[]") or _NUMBER.fullmatch(text):
        return json.loads(text)
    return text


def _name(text):
    if text.startswith('"'):
        return json.JSONDecoder().raw_decode(text)
    match = _NAME.match(text)
    if not match:
        raise ValueError("expected TOON key")
    return match[0], match.end()


def _fields(group):
    fields = {}
    for field in _parts(group[1:-1], ","):
        key, end = _name(field)
        fields[key] = _fields(field[end:]) if field[end:] else None
    return fields


def _row(fields, cells):
    return {key: _row(sub, cells) if sub else next(cells) for key, sub in fields.items()}


def loads(text):
    """Decode documents emitted with default settings, rejecting noncanonical input."""
    text = text.removesuffix("\n")
    lines = []
    for line in text.split("\n") if text else ():
        content = line.lstrip(" ")
        lines.append(((len(line) - len(content)) // 2, content))
    lines.reverse()

    def children(depth):
        while lines and lines[-1][0] == depth:
            yield lines.pop()[1]

    def obj(depth):
        result = {}
        for line in children(depth):
            key, end = _name(line)
            result[key] = read(line[end:], depth)
        return result

    def read(line, depth):
        if line.startswith(":"):
            return _scalar(line[2:]) if line[1:] else obj(depth + 1)
        if line == "[]" or not line.startswith("["):
            return _scalar(line)
        head, tail = _parts(line, ":")
        count, group = head[1:].split("]", 1)
        keyed = count.endswith(":")
        if group:
            fields = _fields(group)
            table = {} if keyed else []
            for row in children(depth + 1):
                if keyed:
                    name, end = _name(row)
                    row = row[end + 2:]
                cells = iter(map(_scalar, _parts(row, ",")))
                data = _row(fields, cells)
                if keyed:
                    table[name] = data
                else:
                    table.append(data)
            return table
        if tail:
            return list(map(_scalar, _parts(tail[1:], ",")))
        items = []
        for item in children(depth + 1):
            body = item[2:]
            if not body:
                items.append({})
            elif body.startswith("[") or len(list(_parts(body, ":"))) == 1:
                items.append(read(body, depth + 1))
            else:
                lines.append((depth + 2, body))
                items.append(obj(depth + 2))
        return items

    try:
        if not lines or (not lines[-1][1].startswith("[") and len(list(_parts(lines[-1][1], ":"))) > 1):
            result = obj(0)
        else:
            result = read(lines.pop()[1], 0)
        # Also validate counts, widths, indentation, escapes and duplicate keys.
        if lines or dumps(result) != text:
            raise ValueError("invalid or noncanonical TOON response")
        return result
    except (StopIteration, IndexError) as exc:
        raise ValueError("incomplete TOON response") from exc
