"""Single-project LSP server. Full text sync, incremental compiler snapshots."""
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from urllib.request import url2pathname


def local_path(uri):
    url = urlsplit(uri)
    if url.scheme != "file" or url.netloc not in ("", "localhost") or url.query or url.fragment:
        raise ValueError("expected a local file URI")
    path = Path(url2pathname(url.path))
    if not path.is_absolute():
        raise ValueError("expected an absolute path")
    return path.resolve()


def units(text):
    return len(text.encode("utf-16-le")) // 2


def position(text, line, column):
    rows = text.split("\n")
    row = min(max(0, line - 1), len(rows) - 1)
    return {"line": row, "character": units(rows[row][:column - 1])}


def read_message(stream):
    size = None
    while True:
        line = stream.readline(8193)
        if not line:
            return None
        if len(line) > 8192:
            raise ValueError("header too long")
        if line in (b"\n", b"\r\n"):
            break
        key, _, value = line.partition(b":")
        if key.lower() == b"content-length":
            size = int(value)
    if size is None or not 0 <= size <= 16 * 1024 * 1024:
        raise ValueError("invalid Content-Length")
    body = stream.read(size)
    if len(body) != size:
        raise ValueError("truncated message")
    return json.loads(body)


def send(**message):
    body = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False).encode()
    sys.stdout.buffer.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
    sys.stdout.buffer.flush()


class Server:
    def __init__(self, root, editor):
        self.root = root
        self.editor = editor
        self.open = {}
        self.symbols = []
        self.published = set()
        self.valid = False
        self.started = self.shutdown = False

    def text(self, path):
        if path in self.open:
            return self.open[path][1]
        return path.read_text(encoding="utf-8")

    def refresh(self):
        errors = {}
        edits = {str(path): text for path, (_, text) in self.open.items()}
        try:
            new = [path for path in self.open if not path.exists()]
            report = self.editor.report(self.root, json.dumps(edits), new_files=new)
            self.symbols = report["symbols"]
            self.valid = True
        except (ValueError, OSError, RecursionError, OverflowError) as exc:
            self.valid = False
            info = getattr(exc, "details", {})
            if "file" in info:
                path = Path(info["file"]).resolve()
                start = position(self.text(path), info["line"], info["column"])
                errors[path] = [dict(range=dict(start=start, end=start), severity=1, source="ai-lang",
                                     code=info["kind"], message=info["message"])]
            else:
                send(method="window/logMessage", params=dict(type=1, message=str(exc)))
        for path in sorted(self.published | errors.keys() | self.open.keys()):
            params = dict(uri=path.as_uri(), diagnostics=errors.get(path, []))
            if path in self.open:
                params["version"] = self.open[path][0]
            send(method="textDocument/publishDiagnostics", params=params)
        self.published = set(errors)

    def location(self, symbol):
        path = Path(symbol["file"])
        start = position(self.text(path), symbol["line"], symbol["column"])
        end = dict(start, character=start["character"] + len(symbol["name"]))
        return dict(uri=path.as_uri(), range=dict(start=start, end=end))

    def lookup(self, method, path, point):
        if path not in self.open:
            raise ValueError("document is not open")
        text = self.text(path)
        module = re.search(r"(?m)^\s*@([a-z]\w*)", text)
        local = module[1] if module else ""
        row = text.split("\n")[point["line"]]
        prefix = row.encode("utf-16-le")[:2 * point["character"]].decode("utf-16-le")
        if method == "textDocument/completion":
            qualified = re.search(r"([a-z]\w*)::\w*$", prefix)
            scope = qualified[1] if qualified else local
            items = [dict(label=s["name"], detail=s["signature"],
                          kind=3 if s["kind"] in ("port", "function") else 22)
                     for s in self.symbols if s["module"] == scope]
            if not qualified:
                items.extend(dict(label=m, kind=9, insertText=m + "::")
                             for m in sorted({s["module"] for s in self.symbols} - {local}))
            return items
        for match in re.finditer(r'"(?:\\.|[^"\\])*"|//.*|(?:(\w+)::)?([a-zA-Z]\w*)', row):
            if match.start() <= len(prefix) <= match.end():
                if not match[2]:
                    return None
                for s in self.symbols:
                    if (s["module"], s["name"]) == (match[1] or local, match[2]):
                        if method == "textDocument/definition":
                            return self.location(s)
                        return {"contents": {"kind": "plaintext", "value": s["signature"]}}
        return None

    def request(self, method, params):
        if method == "initialize":
            if self.started:
                raise ValueError("already initialized")
            uri = params.get("rootUri")
            self.root = (self.root or (local_path(uri) if uri else Path.cwd())).resolve()
            self.started = True
            return {"capabilities": dict(textDocumentSync=dict(openClose=True, change=1, save=True),
                                         completionProvider=dict(triggerCharacters=[":"]),
                                         hoverProvider=True, definitionProvider=True,
                                         documentSymbolProvider=True,
                                          executeCommandProvider=dict(commands=["ai.context", "ai.impact", "ai.explain"]))}
        if not self.started or self.shutdown:
            raise ValueError("server is not active")
        if method == "shutdown":
            self.shutdown = True
            return
        if method in ("initialized", "workspace/didChangeWatchedFiles"):
            return self.refresh()
        if method == "workspace/executeCommand":
            targets = params.get("arguments")
            command = params.get("command")
            if (command not in ("ai.context", "ai.impact", "ai.explain") or not isinstance(targets, list)
                    or not targets or not all(isinstance(t, str) for t in targets)):
                raise ValueError("expected a supported command with qualified symbols")
            if not self.valid:
                raise ValueError("fix project diagnostics before requesting context")
            if command == "ai.context":
                return self.editor.project.context(targets)
            from agent_tools import Analysis
            analysis = Analysis(self.editor.project, self.editor.program)
            return analysis.impact(targets) if command == "ai.impact" else analysis.explain(targets)
        if not method.startswith("textDocument/"):
            raise NotImplementedError
        doc = params["textDocument"]
        path = local_path(doc["uri"])
        if method in ("textDocument/didOpen", "textDocument/didChange"):
            if (path.suffix != ".ai" or not path.is_relative_to(self.root)
                    or any(p in {".git", ".venv", "node_modules", ".ai-cache"}
                           for p in path.relative_to(self.root).parts)):
                raise ValueError("expected a project .ai file")
            version = doc["version"]
            if method.endswith("didOpen"):
                text = doc["text"]
            else:
                changes = params["contentChanges"]
                if not changes or "range" in changes[-1]:
                    raise ValueError("full text synchronization required")
                if path not in self.open or version <= self.open[path][0]:
                    return
                text = changes[-1]["text"]
            self.open[path] = (version, text)
            return self.refresh()
        if method == "textDocument/didClose":
            self.open.pop(path, None)
            return self.refresh()
        if method == "textDocument/didSave":
            return self.refresh()
        if method == "textDocument/documentSymbol":
            return [dict(name=s["name"], kind=12 if s["kind"] in ("function", "port") else 23,
                         location=self.location(s)) for s in self.symbols if Path(s["file"]) == path]
        if method in ("textDocument/completion", "textDocument/hover", "textDocument/definition"):
            return self.lookup(method, path, params["position"])
        raise NotImplementedError


def serve_stdio(root, editor):
    server = Server(root, editor)
    while True:
        try:
            msg = read_message(sys.stdin.buffer)
        except (json.JSONDecodeError, UnicodeError):
            send(id=None, error=dict(code=-32700, message="Parse error"))
            continue
        if msg is None:
            return
        if not isinstance(msg, dict) or not isinstance(msg.get("method"), str):
            send(id=None, error=dict(code=-32600, message="Invalid request"))
            continue
        if msg["method"] == "exit":
            raise SystemExit(0 if server.shutdown else 1)
        if not server.started and msg["method"] != "initialize":
            if "id" in msg:
                send(id=msg["id"], error=dict(code=-32002, message="Server not initialized"))
            continue
        try:
            reply = dict(result=server.request(msg["method"], msg.get("params") or {}))
        except NotImplementedError:
            reply = dict(error=dict(code=-32601, message="Method not found"))
        except (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError) as exc:
            reply = dict(error=dict(code=-32602, message=str(exc)))
        if "id" in msg:
            send(id=msg["id"], **reply)
