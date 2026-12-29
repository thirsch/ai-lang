import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing, contextmanager
from pathlib import Path

import interpreter
from ai import PARSER, Project
from checking import check
from language import Program
from server_host import dispatch, handler_effects, load, make_server, open_store, save
from transpiler import transpile


ROOT = Path(__file__).resolve().parents[1]
PHP = shutil.which("php") or shutil.which(str(ROOT / ".venv/bin/php"))
SQLITE = PHP and subprocess.run([PHP, "-r", 'exit(class_exists("SQLite3") ? 0 : 1);']).returncode == 0
DEMO = ROOT / "demo/table.ai"
FEATURES = ROOT / "tests/fixtures/features.ai"


def build(code):
    return check(Program(Project([("test.ai", code)])))


class Extensions(unittest.TestCase):
    def test_interpreter(self):
        self.assertEqual(interpreter.test(build(FEATURES.read_text())), 33)
        self.assertEqual(interpreter.test(build(DEMO.read_text())), 3)

    def test_types(self):
        build("@m;R{x:I};f():B={xs=[];ys=map(xs,r:r.x);has(xs,R{x:1})};")
        for body in (
            "f():D=1;", "f():I=0.25;", "f():D=1.0+1;", "f():D=0.1234567;",
            "f():D?=mod(1.0,2.0);", "f():Set[B]=set(true);", "f():I=len(set());",
            "f():Set[I]=set(1,2.0);", "f():Dict[I]=dict(1:1);",
            'f():Dict[I]=dict("x":1,"y":false);', 'f():B=has(set(1),"1");',
            'f():I=lookup(dict("k":1),"k");', 'f():I?=parse(I,1);',
            'f():[I]=sort([1],x:true);', "f():B=has(1,2);",
            'R{x:I};f(a:R):R=a.{x:1,x:2};', 'R{x:I};f(a:R):R=a.{y:1};',
            'R{x:I};f(a:R):R=a.{x:"S"};', 'f():I=1.{x:2};',
            'f():I=server::now();',
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                build("@bad;" + body)

    def test_context(self):
        project = Project([(DEMO, DEMO.read_text())])
        code = project.context(["table::play"])
        self.assertIn("$save(", code)
        self.assertNotIn("$load(", code)
        self.assertIn("t.{version:", code)
        PARSER.parse(code, start="context")

    @unittest.skipUnless(PHP, "requires PHP")
    def test_php(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "app.php")
            for fixture in (DEMO, FEATURES):
                program = build(fixture.read_text())
                for native in (True, False):
                    path.write_text(transpile(program, cli=True, native_int=native))
                    result = subprocess.run([PHP, path, "test"], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(result.stdout.strip(), f"{len(program.tests)} tests passed")
            path.write_text(transpile(build(FEATURES.read_text())))
            host = r'''require $argv[1];
                echo AiLang\features\wire(['cards'=>[], 'tags'=>['x'], 'scores'=>['0'=>9]]);'''
            result = subprocess.check_output([PHP, "-r", host, path])
            self.assertEqual(json.loads(result), {"cards": [], "tags": ["x"], "scores": {"0": 9}})


@contextmanager
def python_server(path, source=DEMO, handler="table::handle", vm=False):
    program = build(source.read_text())
    if vm:
        from ai_compiler import compile_program
        from vm import image
        program = image(compile_program(program, handler))
    with make_server(program, handler, 0, path) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def php_server(folder, db, source=DEMO, handler="table::handle"):
    path = folder / "table.php"
    subprocess.run([sys.executable, ROOT / "ai.py", "transpile", source,
                    "--http", handler, "-o", path], check=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with subprocess.Popen([PHP, "-S", f"127.0.0.1:{port}", path], cwd=folder,
                          env={**os.environ, "AI_DB": str(db)}, stderr=subprocess.PIPE) as process:
        try:
            message = process.stderr.readline()
            if b"started" not in message:
                raise RuntimeError(message)
            yield port
        finally:
            process.terminate()
            process.wait(timeout=5)


def request(port, path, body=None):
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as client:
        client.request("GET" if body is None else "POST", path, body=body,
                       headers={"Content-Type": "application/json"})
        response = client.getresponse()
        return response.status, json.loads(response.read())


class Server(unittest.TestCase):
    def test_inventory_order_is_atomic_and_versioned(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp, "stock.sqlite")
            args = (ROOT / "samples/inventory/inventory.ai", "inventory::handle")
            with python_server(db, *args) as port:
                self.assertEqual(request(port, "/stock"), (200, {"version": 0, "items": {}}))
                lines = [{"sku": "A", "qty": 2}, {"sku": "B", "qty": 4}]
                self.assertEqual(request(port, "/receive", json.dumps(dict(version=0, lines=lines)))[0], 200)
            with python_server(db, *args, vm=True) as port:
                bad = json.dumps(dict(version=1, lines=[lines[0], lines[0]]))
                self.assertEqual(request(port, "/orders", bad)[0], 422)
                self.assertEqual(request(port, "/stock")[1], {"version": 1, "items": {"A": 2, "B": 4}})
                order = json.dumps(dict(version=1, lines=[lines[0]]))
                self.assertEqual(request(port, "/orders", order)[0], 200)
                self.assertEqual(request(port, "/orders", order)[0], 409)
            if SQLITE:
                with php_server(Path(temp), db, *args) as port:
                    self.assertEqual(request(port, "/stock")[1], {"version": 2, "items": {"A": 0, "B": 4}})

    def test_compare_and_save(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "state.sqlite")
            with closing(open_store(path)) as first, closing(open_store(path)) as second:
                self.assertTrue(save(first, "t", 0, "initial"))
                self.assertFalse(save(second, "t", 0, "duplicate"))
                version = load(second, "t")["some"]["version"]
                self.assertTrue(save(first, "t", version, "new"))
                self.assertFalse(save(second, "t", version, "stale"))
                self.assertEqual(load(first, "t"), {"some": {"version": 2, "data": "new"}})

    def test_host_ports(self):
        program = build("""@host;
            f(r:server::Request):server::Response~server::now,server::random={
              n=server::now();
              server::reply(200,json([n>0,server::random(1)==some(0),server::random(0)==none(),
                                     server::header(r,"x-test")==some("a")]))
            };""")
        req = {"method": "GET", "path": "/", "headers": {"x-test": "a"}, "body": ""}
        self.assertEqual(json.loads(dispatch(program, "host::f", req)["body"]), [True] * 4)
        with self.assertRaises(ValueError):
            handler_effects(build("@m;f():I=1;"), "m::f")
        with self.assertRaises(ValueError):
            make_server(build(DEMO.read_text()), "table::handle", 0, None)

    def exercise(self, port):
        self.assertEqual(request(port, "/table?demo=1")[1]["version"], 0)
        self.assertEqual(request(port, "/play", "{}")[0], 400)
        self.assertEqual(request(port, "/play", '{"version":0,"card":"X"}')[0], 422)
        move = '{"version":0,"card":"HA"}'
        self.assertEqual(request(port, "/play", move),
                         (200, {"version": 1, "hand": ["EU", "G10"], "played": ["HA"]}))
        self.assertEqual(request(port, "/play", move)[0], 409)
        self.assertEqual(request(port, "/other")[0], 404)

    def test_http_interpreter(self):
        with tempfile.TemporaryDirectory() as temp:
            with python_server(Path(temp, "table.sqlite")) as port:
                self.exercise(port)

    @unittest.skipUnless(SQLITE, "requires PHP SQLite3")
    def test_http_php_interoperability(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp, "table.sqlite")
            with php_server(Path(temp), db) as port:
                self.exercise(port)
            with python_server(db) as port:
                self.assertEqual(request(port, "/table")[1]["played"], ["HA"])
                self.assertEqual(request(port, "/play", '{"version":1,"card":"EU"}')[0], 200)
            with php_server(Path(temp), db) as port:
                self.assertEqual(request(port, "/table")[1]["version"], 2)
