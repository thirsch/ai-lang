"""Wire representations for structured CLI responses and JSON Lines workers."""
import json
import sys

from agent_tools import cost_function
import toon


def compact(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def grouped(reply):
    """Factor constant scalar columns out of uniform top-level record arrays."""
    data = reply.copy()
    schema = {}
    for key, rows in reply.items():
        if not isinstance(rows, list) or len(rows) < 2 or not isinstance(rows[0], dict):
            continue
        first = rows[0]
        if not all(isinstance(row, dict) and row.keys() == first.keys() for row in rows):
            continue
        constants = {k: v for k, v in first.items()
                     if not isinstance(v, (list, dict, float))
                     and all(type(row[k]) is type(v) and row[k] == v for row in rows)}
        columns = [k for k in first if k not in constants]
        schema[key] = [constants, columns]
        data[key] = [[row[k] for k in columns] for row in rows]
    return dict(grouped=schema, data=data)


def frame(reply, mode, stream=False):
    if mode == "toon":
        document = toon.dumps(reply)
        return (compact(dict(toon=document)) if stream else document) + "\n"
    if mode == "grouped":
        reply = grouped(reply)
    return compact(reply) + "\n"


def decode(message):
    """Read an ai-lang reply (standalone or one LF-delimited worker frame)."""
    if not message.startswith("{"):
        return toon.loads(message)
    obj = json.loads(message)
    if "ok" in obj:
        return obj
    if "toon" in obj:
        return toon.loads(obj["toon"])
    data = obj["data"]
    for key, (constants, fields) in obj["grouped"].items():
        data[key] = [constants | dict(zip(fields, row, strict=True)) for row in data[key]]
    return data


class Responses:
    def __init__(self, mode, encoding="utf8", stream=False):
        self.mode = mode
        self.stream = stream
        self.measure = cost_function(encoding) if mode == "auto" else None

    def render(self, reply):
        if self.mode != "auto":
            return frame(reply, self.mode, self.stream)
        candidates = (frame(reply, mode, self.stream) for mode in ("json", "grouped", "toon"))
        return min(candidates, key=self.measure)

    def write(self, reply):
        sys.stdout.buffer.write(self.render(reply).encode("utf-8"))
        if self.stream:
            sys.stdout.buffer.flush()
