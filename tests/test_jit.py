import json
import os
import shutil
import socket
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile

from test_execution import EDGE, PHP, ROOT, arithmetic
from test_extensions import request
from tools.pack_jit import package


CLI = ROOT / "jit/cli.php"


@contextmanager
def web(root, router="index.php"):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with subprocess.Popen([PHP, "-S", f"127.0.0.1:{port}", router], cwd=root / "public",
                          stderr=subprocess.PIPE) as proc:
        try:
            message = proc.stderr.readline()
            if b"started" not in message:
                raise RuntimeError(message)
            yield port
        finally:
            proc.terminate()
            proc.wait(timeout=5)


@unittest.skipUnless(PHP, "requires PHP")
class JIT(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "src"
        self.src.mkdir()
        self.cache = self.root / "cache"

    def cli(self, action, *args, fail=False):
        proc = subprocess.run([PHP, CLI, action, self.src, self.cache, *args],
                              text=True, capture_output=True, timeout=15)
        if fail:
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn("Fatal error", proc.stderr)
            return proc.stderr
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        return proc.stdout

    def build(self):
        return json.loads(self.cli("build"))

    def source(self, name, text):
        (self.src / (name + ".ai")).write_text("@" + name + ";\n" + text)

    def test_reference_corpus(self):
        for folder in ("examples", "demo", "tests/fixtures"):
            for path in (ROOT / folder).glob("*.ai"):
                shutil.copy(path, self.src)
        (self.src / "edge.ai").write_text(EDGE)
        (self.src / "numbers.ai").write_text(arithmetic())
        self.assertEqual(self.cli("test"), "252 tests passed\n")
        self.assertEqual(self.cli("run", "bill::total", '[[{"qty":5,"cents":40}]]'), '{"ok":200}\n')
        self.assertEqual(self.build()["rebuilt"], [])

    def test_incremental_api_and_content_hash(self):
        self.source("item", "R{x:I};make():R=R{x:1};")
        self.source("api", "read():item::R=item::make();")
        self.source("view", "number():I=api::read().x;")
        self.source("other", "value():I=42;")
        old = self.build()
        self.assertEqual(set(old["rebuilt"]), {"item","api","view","other"})
        self.assertEqual(self.build()["rebuilt"], [])
        path = self.src / "item.ai"
        original_time = path.stat().st_mtime_ns
        self.source("item", "R{x:I};make():R=R{x:9};")
        os.utime(path, ns=(original_time, original_time))
        current = self.build()
        self.assertEqual(current["rebuilt"], ["item"])
        for key in ("module:api", "module:view", "module:other", "runtime", "schema"):
            self.assertEqual(current["files"][key], old["files"][key])
        self.assertNotEqual(current["files"]["module:item"], old["files"]["module:item"])
        self.assertEqual(self.cli("run", "view::number"), "9\n")
        self.source("item", 'R{x:S};make():R=R{x:"9"};')
        self.assertIn("view::number", self.cli("build", fail=True))
        self.assertEqual(json.loads((self.cache / "current.json").read_text())["id"], current["id"])
        self.source("view", "number():S=api::read().x;")
        self.assertEqual(set(self.build()["rebuilt"]), {"item","api","view"})
        path.unlink()
        self.assertIn("unknown type", self.cli("build", fail=True))

    def test_generic_cache_invalidation(self):
        self.source("types", "Box[T]{value:T};")
        self.source("numbers", "Number=types::Box[I];")
        self.source("app", "get(n:numbers::Number):I=n.value;#get(numbers::Number{value:3})=3;")
        self.assertEqual(self.cli("test"), "1 tests passed\n")
        previous = self.build()
        self.source("types", "Box[T]{value:[T]};")
        self.cli("build", fail=True)
        self.assertEqual(json.loads((self.cache / "current.json").read_text())["id"], previous["id"])
        self.source("app", "get(n:numbers::Number):[I]=n.value;")
        self.assertEqual(set(self.build()["rebuilt"]), {"types", "numbers", "app"})

    def test_reject_invalid_grammar_types_and_effects(self):
        for invalid in (
            "f():I=;", "f(x:I,x:B):I=x;", "f():I=1<2<3;", "f():I=oops();",
            "f():I=len([]);", "f(x:I?):I=case(x){some(n):n};", "f():I=1;#f()=true;",
            "R{x:I};f(a:R):R=a.{x:false};", "f(x:I):I={x=4;x};",
            "f():I=1;#f()=1+0;", "f():I=2;#f()=1~[f()=2];",
            "$p():I;f():I=p();", "$p():I;f():I~p=g();g():I~p=f();",
            "f(x:I?):I!S=ok(x?);", "f():Set[B]=set(true);", "f():I=01;",
            "Box[T,T]{x:T};", "Box[I]{x:I};", "Box[T]{x:T};Bad=Box[I,S];",
            "Box[T]{xs:Set[T]};Bad=Box[B];", "Box[T]{x:T};f(x:Box):I=0;",
            "id[T](x:T):T=1;", "id[T](x:T):T=x;f():I=id(true);", "$bad[T](x:T):T;",
            "Choice[T]=A(T)|Z;Bad=Choice[I](One);", "Choice[T]=A(T);Bad=Choice[S];",
            "id[T](x:T):S=json(x);", "id[T](x:T):T=x+x;", "id[T,T](x:T):T=x;",
        ):
            with self.subTest(invalid=invalid):
                self.source("bad", invalid)
                self.cli("build", fail=True)
                self.assertFalse((self.cache / "current.json").exists())

    def test_generic_call_and_variant_invalidation(self):
        self.source("types", "Choice[T]=A(T)|Z;id[T](x:T):T=x;#id(7)=7;#id(true)=true;")
        self.source("app", "N=types::Choice[I](Number,Empty);f():N=types::id(Number(3));#f()=Number(3);")
        self.assertEqual(self.cli("test"), "3 tests passed\n")
        self.assertEqual(self.build()["rebuilt"], [])
        self.source("types", "Choice[T]=A(T)|Z;id[T](x:T):[T]=[x];")
        self.cli("build", fail=True)
        self.source("app", "N=types::Choice[I](Number,Empty);f():[N]=types::id([Number(3)]);")
        self.cli("build", fail=True)
        self.source("app", "N=types::Choice[I](Number,Empty);f():[N]=types::id(Number(3));#f()=[Number(3)];")
        self.assertEqual(self.cli("test"), "1 tests passed\n")

    def test_parallel_builds(self):
        self.source("a", "foo():I=3;")
        self.source("b", "bar():I=a::foo();")
        with ThreadPoolExecutor(max_workers=6) as pool:
            builds = list(pool.map(lambda _: self.build(), range(12)))
        self.assertEqual(len({b["id"] for b in builds}), 1)
        self.assertEqual(sum(bool(b["rebuilt"]) for b in builds), 1)
        self.assertEqual(self.cli("run", "b::bar"), "3\n")

    def test_php_only_package_and_rollback(self):
        package(self.root / "demo.zip")
        with ZipFile(self.root / "demo.zip") as archive:
            archive.extractall(self.root)
        self.assertFalse(list(self.root.rglob("*.py")))
        self.assertEqual({p.name for p in (self.root / "public").iterdir()}, {"index.php", ".htaccess"})
        self.source("table", "handle(r:server::Request):server::Response=server::reply(200,json(msg::n()));")
        self.source("msg", "n():I=;")
        active = self.root / "var/cache/current.json"
        with web(self.root) as port:
            self.assertEqual(request(port, "/")[0], 503)
            self.source("msg", "n():I=1;")
            self.assertEqual(request(port, "/"), (200, 1))
            first = active.read_bytes()
            self.source("msg", "n():I=false;")
            for _ in range(2):
                self.assertEqual(request(port, "/"), (200, 1))
            self.assertEqual(active.read_bytes(), first)
            marker = self.src / ".uploading"
            marker.touch()
            self.source("msg", "n():I=2;")
            self.assertEqual(request(port, "/"), (200, 1))
            marker.unlink()
            self.assertEqual(request(port, "/"), (200, 2))
            self.assertNotEqual(active.read_bytes(), first)
            compiler = self.root / "ai-lang/jit/Emitter.php"
            before = json.loads(active.read_bytes())
            compiler.write_text(compiler.read_text() + "\n// updated\n")
            self.assertEqual(request(port, "/"), (200, 2))
            self.assertNotEqual(before["compiler"], json.loads(active.read_bytes())["compiler"])

    def test_packaged_table(self):
        if subprocess.run([PHP, "-r", 'exit(class_exists("SQLite3") || (class_exists("PDO") && '
                           'in_array("sqlite", PDO::getAvailableDrivers())) ? 0 : 1);']).returncode:
            self.skipTest("requires PHP SQLite")
        package(self.root / "table.zip")
        with ZipFile(self.root / "table.zip") as archive:
            archive.extractall(self.root)
        with web(self.root) as port:
            self.assertEqual(request(port, "/table")[1]["version"], 0)
            move = '{"version":0,"card":"HA"}'
            self.assertEqual(request(port, "/play", move)[1]["played"], ["HA"])
            self.assertEqual(request(port, "/play", move)[0], 409)
