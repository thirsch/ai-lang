"""HTTP development host and typed standard-library port implementations."""

import secrets
import mimetypes
import sqlite3
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer

from interpreter import run


PORTS = {"server::load", "server::save", "server::now", "server::random"}
MAX_BODY = 1_048_576


def handler_effects(program, name):
    fn = program.functions.get(name)
    if (not fn or not fn.body or fn.generics or list(fn.params.values()) != ["server::Request"]
            or fn.result not in {"server::Response", "server::WebResponse"}):
        raise ValueError(f"{name}: expected server::Request and server::Response or server::WebResponse")
    if fn.effects - PORTS:
        raise ValueError(f"{name}: unsupported HTTP ports: {sorted(fn.effects - PORTS)}")
    return sorted(fn.effects)


def load(db, key):
    row = db.execute("SELECT version,data FROM ai_entries WHERE key=?", (key,)).fetchone()
    return {"none": None} if row is None else {"some": {"version": row[0], "data": row[1]}}


def save(db, key, expected, data):
    if not 0 <= expected < 2**63 - 1:
        return False
    with db:
        if expected == 0:
            cursor = db.execute("INSERT OR IGNORE INTO ai_entries VALUES (?,1,?)", (key, data))
        else:
            cursor = db.execute("UPDATE ai_entries SET version=version+1,data=? WHERE key=? AND version=?",
                                (data, key, expected))
        return cursor.rowcount == 1


def open_store(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS ai_entries (key TEXT PRIMARY KEY, version INTEGER NOT NULL, data TEXT NOT NULL)")
    return db


def dispatch(program, name, request, db=None):
    ports = {
        "server::now": lambda: time.time_ns() // 1_000_000,
        "server::random": lambda n: {"some": secrets.randbelow(n)} if 0 < n < 2**63 else {"none": None},
    }
    if db is not None:
        ports.update({"server::load": lambda key: load(db, key),
                      "server::save": lambda key, version, data: save(db, key, version, data)})
    return run(program, name, [request], ports=ports)


def make_server(program, name, port, db_path, *, assets=None):
    effects = handler_effects(program, name)
    uses_db = bool(set(effects) & {"server::load", "server::save"})
    if uses_db and db_path is None:
        raise ValueError("--db is required for server::load or server::save")

    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, data, html=False):
            body = data.encode("utf-8")
            self.send_response(status)
            mime = "text/html" if html else "application/json"
            self.send_header("Content-Type", f"{mime}; charset=utf-8")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def handle_request(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 0 or self.headers.get("Transfer-Encoding"):
                    raise ValueError
                if length > MAX_BODY:
                    return self.respond(413, '{"error":"body too large"}')
                body = self.rfile.read(length).decode("utf-8")
            except ValueError:
                return self.respond(400, '{"error":"invalid request"}')
            request = {"method": self.command, "path": self.path.partition("?")[0],
                       "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body}
            if assets and self.command in ("GET", "HEAD") and request["path"] in assets:
                file = assets[request["path"]]
                content = file.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(file.name)[0] or "application/octet-stream")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(content)
                return
            try:
                if uses_db:
                    with closing(open_store(db_path)) as db:
                        result = dispatch(program, name, request, db)
                else:
                    result = dispatch(program, name, request)
                if not 200 <= result["status"] <= 599:
                    raise ValueError("invalid HTTP status")
            except (ValueError, sqlite3.Error, RecursionError, OverflowError):
                return self.respond(500, '{"error":"server error"}')
            self.respond(result["status"], result["body"], result.get("html", False))

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = handle_request

    if not 0 <= port <= 65535:
        raise ValueError("invalid port")
    return HTTPServer(("127.0.0.1", port), Handler)


def serve(program, name, port, db_path):
    with make_server(program, name, port, db_path) as server:
        print(f"http://127.0.0.1:{server.server_port} -> {name}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
