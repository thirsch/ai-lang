import json
import http.client
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, closing
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import threading
import unittest

import interpreter
import packages
import native_build
import registry
from ai import Project
from ai_compiler import build as archive, compile_program
from checking import check
from language import Program
from test_execution import ROOT, PHP, EDGE, arithmetic, build
import test_extensions
from test_extensions import DEMO, python_server, request
from transpiler import transpile
from vm import image


class EditorTests(unittest.TestCase):
    def test_worker_reuses_bodies_and_invalidates_changed_interfaces(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            lib = root / "lib.ai"
            lib.write_text("@lib;value():I=1;")
            (root / "app.ai").write_text("@app;main():I=lib::value();")
            snapshots = [{}, {str(lib): "@lib;value():I=2;"},
                         {str(lib): "@lib;value():B=true;"}, {str(lib): "@lib;value():I=;"},
                         {str(root / "unknown.ai"): ""}, {str(lib): "@lib;value():I=2;"},
                         {str(lib): "@lib;$port():I;value():I=port();"}, {}]
            result = subprocess.check_output(
                [sys.executable, ROOT / "ai.py", "check", root, "--editor-stream"],
                input="".join(json.dumps(s) + "\n" for s in snapshots), text=True, timeout=15)
            reports = list(map(json.loads, result.splitlines()))
            self.assertEqual([r.get("reused") for r in reports], [0, 1, None, None, None, 2, None, 1])
            self.assertEqual([r["diagnostics"][0]["kind"] for r in reports if not r["ok"]],
                             ["type", "syntax", "input", "effects"])
            self.assertEqual(lib.read_text(), "@lib;value():I=1;")


class GenericRecords(unittest.TestCase):
    def test_generic_inference_and_ordered_effects(self):
        project = Project([
            ("lib.ai", """@lib;
                Maybe[T]=Just(T)|Nothing;
                $audit(i:I):B;
                identity[T](x:T):T=x;
                #identity(true)=true;
                #identity([1])=[1];
                checked[T](x:T):T?~audit={audit(1)=>some(identity(x));none()};
                #checked("ok")=some("ok")~[audit(1)=true];
            """),
            ("app.ai", """@app;
                Number=lib::Maybe[I](Value,Missing);
                f():Number?~lib::audit=lib::checked(Value(lib::identity(3)));
                #f()=some(Value(3))~[lib::audit(1)=true];
                g():I=lib::identity(1)+len(lib::identity("x"));
                #g()=2;
            """)
        ])
        text = project.context(["app::f"])
        self.assertIn("checked[T](x:T):T?~audit;", text)
        self.assertIn("Maybe[T]=Just(T)|Nothing;", text)
        program = check(Program(project))
        self.assertEqual(interpreter.test(program), 5)
        self.assertEqual(interpreter.test(program, compiled=image(compile_program(program))), 5)
        with self.assertRaisesRegex(ValueError, "concrete entry"):
            compile_program(program, "lib::identity")
        if native_build.go_tool():
            self.assertEqual(native_build.test_native(program), "5 tests passed")
        if PHP:
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp, "app.php")
                path.write_text(transpile(program, cli=True))
                self.assertEqual(subprocess.check_output([PHP, path, "test"], text=True), "5 tests passed\n")

    def test_distinct_instances_and_context(self):
        project = Project([
            ("types.ai", "@types;Pair[A,Z]{left:A,right:[Z]};"),
            ("use.ai", """@use;Numbers=types::Pair[I,D];Other=types::Pair[S,B];
             read(x:Numbers):[D]=x.right;
             #read(Numbers{left:1,right:[0.6]})=[0.6];"""),
        ])
        context = project.context(["use::read"])
        self.assertIn("Pair[A,Z]", context)
        self.assertNotIn("Other", context)
        p = check(Program(project))
        self.assertEqual(interpreter.test(p), 1)
        self.assertEqual(interpreter.test(p, compiled=image(compile_program(p))), 1)
        if PHP:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "app.php"
                path.write_text(transpile(p, cli=True))
                self.assertEqual(subprocess.check_output([PHP, path, "test"], text=True), "1 tests passed\n")

    def test_invalid_instantiations(self):
        for source in ("Box[T,T]{x:T};", "Box[I]{x:I};", "Box[T]{x:T};Bad=Box[I,S];",
                       "Box[T]{xs:Set[T]};Bad=Box[B];", "Box[T]{x:T};f(x:Box):I=0;",
                       "Box[T]{x:T};A=Box[I];Z=Box[I];f(x:A):Z=x;",
                       "R{x:I};Fake=R[S];", "Box[T]{x:Missing};", "T=A;Box[T]{x:T};",
                       "id[T](x:T):T=1;", "id[T](x:T):T=x;f():I=id(true);", "$bad[T](x:T):T;",
                       "Choice[T]=A(T)|Z;Bad=Choice[I](One);", "Choice[T]=A(T);Bad=Choice[S];",
                       "id[T](x:T):S=json(x);", "id[T](x:T):T=x+x;", "id[T,T](x:T):T=x;",
                       "id[T](x:T):T=x;f():I=len(id([]));", "id[T](x:T):T=x;#id(1)=false;"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                build("@bad;" + source)


class Packages(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / "app"
        self.cli("init", "app", cwd=self.root)

    def cli(self, *args, cwd=None, fail=False):
        result = subprocess.run([sys.executable, ROOT / "ai.py", *args], cwd=cwd or self.app,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, int(fail), result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr if fail else result.stdout

    def test_transitive_lock_and_vendor(self):
        lib = self.root / "lib"
        self.cli("init", "lib", cwd=self.root)
        self.cli("add", "std:stats", cwd=lib)
        source = lib / "main.ai"
        source.write_text("@lib;total(xs:[I]):I=stats::sum(xs);")
        self.cli("add", "../lib")
        (self.app / "main.ai").write_text("@main;main():I=lib::total([3,5]);#main()=8;")
        lock = self.app / "ai.lock"
        before = lock.read_bytes()
        self.assertNotIn(str(self.root), before.decode())
        self.assertEqual(set(json.loads(before)["packages"]), {"lib", "stats"})
        self.assertEqual(self.cli("run", "--vm"), "8\n")
        self.cli("lock")
        self.assertEqual(before, lock.read_bytes())
        self.cli("vendor", "build/src")
        self.assertEqual(self.cli("run", "build/src"), "8\n")
        self.cli("vendor", "build/src", fail=True)
        if PHP:
            self.assertEqual(subprocess.check_output([PHP, ROOT / "jit/cli.php", "run", "build/src",
                                                      "build/cache", "main::main"], cwd=self.app, text=True), "8\n")
        source.write_text(source.read_text() + "\n// changed")
        self.assertIn("dependencies changed", self.cli("run", fail=True))
        self.cli("lock")
        self.assertNotEqual(before, lock.read_bytes())
        self.cli("remove", "lib")
        self.assertEqual(json.loads(lock.read_text())["packages"], {})
        self.assertIn("unknown lib::total", self.cli("check", fail=True))

    def test_cycle_and_library_resolution(self):
        self.assertIn("cycle", self.cli("add", ".", fail=True))
        self.assertIn("relative paths", self.cli("add", "https://example.invalid", fail=True))
        self.cli("add", "std:text")
        (self.app / "main.ai").write_text('@main;main():S=text::repeat("a",3);')
        self.assertEqual(self.cli("run"), '"aaa"\n')
        index = json.loads(self.cli("symbols"))
        symbol = next(s for s in index if s["name"] == "repeat")
        self.assertEqual((symbol["module"], symbol["params"]), ("text", ["s", "n"]))
        self.assertEqual(len(packages.sources(self.app)), 2)

    def test_static_registry_and_pinned_fetch(self):
        folder = self.root / "registry"
        library = self.root / "prices"
        self.cli("init", "prices", cwd=self.root)
        self.cli("publish", folder, cwd=ROOT / "stdlib/packages/stats")
        self.cli("add", "stats@0.1.0", "--registry", folder, cwd=library)
        (library / "main.ai").write_text("@prices;cost(xs:[I]):I=stats::sum(xs);#cost([2,4])=6;")
        self.cli("publish", folder, cwd=library)
        (library / "main.ai").write_text("@prices;cost(xs:[I]):I=0;")
        self.assertIn("bump the version", self.cli("publish", folder, cwd=library, fail=True))
        handler = partial(SimpleHTTPRequestHandler, directory=folder)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                self.assertEqual(self.cli("search", "pri", "--registry", url), "prices@0.1.0\n")
                self.cli("add", "prices@0.1.0", "--registry", url)
                lock = (self.app / "ai.lock").read_bytes()
                self.assertNotIn(url.encode(), lock)
                self.assertEqual(set(json.loads(lock)["packages"]), {"prices", "stats"})
                shutil.rmtree(self.app / ".ai-cache")
                self.assertIn("missing from cache", self.cli("check", fail=True))
                (folder / "index.json").unlink()
                self.cli("fetch", "--registry", url)
                self.assertEqual((self.app / "ai.lock").read_bytes(), lock)
            finally:
                server.shutdown()
                thread.join()
        (self.app / "main.ai").write_text("@main;main():I=prices::cost([12,30]);")
        self.assertEqual(self.cli("run"), "42\n")
        next((self.app / ".ai-cache").rglob("*.ai")).write_text("@tampered;")
        self.assertIn("checksum mismatch", self.cli("lock", fail=True))
        shutil.rmtree(self.app / ".ai-cache")
        for path in folder.glob("*.json"):
            path.write_bytes(b"{}")
        self.assertIn("checksum mismatch", self.cli("fetch", "--registry", folder, fail=True))
        self.assertIn("HTTPS", self.cli("search", "--registry", "http://example.invalid", fail=True))

    def test_registry_rejects_local_paths_and_failing_examples(self):
        self.cli("init", "lib", cwd=self.root)
        (self.root / "lib/main.ai").write_text("@lib;value():I=1;")
        self.cli("add", "../lib")
        self.assertIn("exact versions", self.cli("publish", self.root / "out", fail=True))
        (self.app / "main.ai").write_text("@main;main():I=1;#main()=2;")
        self.assertIn("expected 2", self.cli("publish", self.root / "out", fail=True))
        self.assertFalse((self.root / "out").exists())

    def test_registry_rejects_unsafe_packages_before_writing(self):
        folder = self.root / "registry"
        folder.mkdir()
        manifest = dict(name="lib", version="1.0.0", dependencies={})
        for data, sources in (
            (manifest, {"../escape.ai": "@lib;"}),
            (manifest | {"dependencies": {"other": "../other"}}, ["@lib;"]),
            (manifest | {"name": "another"}, ["@lib;"]),
        ):
            blob = registry.encode(dict(manifest=data, sources=sources))
            sha = registry.digest(blob)
            (folder / (sha + ".json")).write_bytes(blob)
            (folder / "index.json").write_bytes(registry.encode({"lib@1.0.0": sha}))
            with self.assertRaises(ValueError):
                registry.Registry(self.app, str(folder)).get("lib", "1.0.0")
            self.assertFalse((self.app / ".ai-cache").exists())
        self.assertFalse((self.app / "escape.ai").exists())


@contextmanager
def native_server(path, *args):
    with subprocess.Popen([path, "--port", "0", *args], env=dict(os.environ, PATH=""),
                          text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            message = proc.stdout.readline()
            if not message.startswith("http://127.0.0.1:"):
                raise RuntimeError(proc.stderr.read())
            yield int(message.split()[0].rsplit(":", 1)[1])
        finally:
            proc.terminate()
            proc.wait(timeout=10)


@unittest.skipUnless(native_build.go_tool(), "native backend requires Go")
class Native(unittest.TestCase):
    def test_cross_target(self):
        program = build("@app;answer():I=42;")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "answer.exe")
            native_build.build_native(program, "app::answer", path, target="windows/amd64")
            with path.open("rb") as file:
                self.assertEqual(file.read(2), b"MZ")
            with self.assertRaisesRegex(ValueError, "unsupported target"):
                native_build.build_vm(path, target="unknown/cpu")
            with path.open("rb") as file:
                self.assertEqual(file.read(2), b"MZ")

    def test_http_and_standard_ports(self):
        program = build("""@host;
            serve(r:server::Request):server::WebResponse~server::now,server::random={
                r.path=="/"=>server::html(200,"home");
                server::data(200,json([server::now()>0,server::random(1)==some(0),
                    server::random(0)==none(),server::header(r,"x-test")==some("a")]))
            };""")
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / ("web.exe" if os.name == "nt" else "web")
            native_build.build_native(program, "host::serve", exe, http=True)
            with native_server(exe) as port:
                with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=10)) as client:
                    client.request("GET", "/check", headers={"X-Test": "a"})
                    self.assertEqual(json.loads(client.getresponse().read()), [True] * 4)
                    client.request("HEAD", "/?ignored=1")
                    response = client.getresponse()
                    self.assertEqual(response.getheader("Content-Type"), "text/html; charset=utf-8")
                    self.assertEqual(response.read(), b"")
                    client.request("POST", "/", body=b"\xff")
                    self.assertEqual(client.getresponse().status, 400)
                limit = 1 << 20
                self.assertEqual(request(port, "/check", "a" * limit)[0], 200)
                # Let the server reject the declared length before sending a body.
                # Otherwise an early 413 can race with the client's socket write.
                with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=10)) as client:
                    client.request("POST", "/", headers={"Content-Length": str(limit + 1),
                                                        "Expect": "100-continue"})
                    response = client.getresponse()
                    self.assertEqual(response.status, 413)
                    self.assertEqual(json.loads(response.read()), {"error": "body too large"})

    def test_sqlite_http_interoperability(self):
        probe = subprocess.run([native_build.go_tool(), "list", "-mod=readonly", "-deps", "modernc.org/sqlite"],
                               cwd=ROOT / "native", stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               env=dict(os.environ, GOPROXY="off", GOTOOLCHAIN="local", CGO_ENABLED="0"))
        if probe.returncode:
            self.skipTest("prime the optional SQLite cache with 'go mod download' under native/")
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / ("table.exe" if os.name == "nt" else "table")
            db = Path(temp) / "table data.sqlite"
            native_build.build_native(build(DEMO.read_text()), "table::handle", exe, http=True)
            result = subprocess.run([exe], capture_output=True, timeout=10)
            self.assertIn(b"--db is required", result.stderr)
            with native_server(exe, "--db", db) as port:
                test_extensions.Server.exercise(self, port)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    def move(_):
                        return request(port, "/play", '{"version":1,"card":"EU"}')[0]
                    self.assertEqual(sorted(pool.map(move, range(2))), [200, 409])
            with python_server(db) as port:
                self.assertEqual(request(port, "/table")[1]["version"], 2)
                self.assertEqual(request(port, "/play", '{"version":2,"card":"G10"}')[0], 200)
            if test_extensions.SQLITE:
                with test_extensions.php_server(Path(temp), db) as port:
                    self.assertEqual(request(port, "/table")[1]["version"], 3)
            with native_server(exe, "--db", db) as port:
                self.assertEqual(request(port, "/table")[1]["played"], ["HA", "EU", "G10"])

    def test_integer_pipeline_overflow_and_port_order(self):
        program = build("""@m;
            $touch(n:I):I;
            $seed():I;
            sum(xs:[I],n:I):I={ys=map(xs,x:x*2);fold(keep(ys,y:y>n),n,a,v:a+v)};
            #sum([1,3,5],2)=18;
            #sum([4611686018427387904],0)=9223372036854775808;
            #sum([4611686018427387903,1],0)=9223372036854775808;
            filtered(n:I):I=fold(map(keep(range(n),i:i>1),x:x*3),0,s,k:s+k);
            #filtered(4)=15;
            #filtered(-2)=0;
            count(n:I):I={xs=map(range(n),x:x*2);fold(xs,len(xs),a,y:a+y)};
            #count(3)=9;
            ordered():I~touch,seed=fold(map(range(2),i:touch(i)),seed(),s,k:s+k);
            #ordered()=9223372036854775808~[touch(0)=1,touch(1)=9223372036854775807,seed()=0];
        """)
        self.assertEqual(interpreter.test(program), 7)
        self.assertIn("return acc,true", native_build.generate(program, "m::sum"))
        self.assertEqual(native_build.test_native(program), "7 tests passed")
        self.assertEqual(native_build.test_native(program, vm=True), "7 tests passed")

    def test_integer_loops_and_overflow_replay(self):
        program = build(r'''@loops;
            $values():[I];
            $seed():I;
            $touch(n:I):I;
            total():I~values,seed=fold(values(),seed(),a,x:a+x);
            #total()=9223372036854775808~[values()=[2,2],seed()=9223372036854775804];
            #total()=0~[values()=[9223372036854775808,-9223372036854775808],seed()=0];
            delta(n:I):I=n-1;
            differences(xs:[I]):[I]=map(xs,x:delta(x));
            #differences([1,-9223372036854775808])=[0,-9223372036854775809];
            times(xs:[I],m:I):[I]=map(xs,x:x*m);
            #times([1,-9223372036854775808],-1)=[-1,9223372036854775808];
            #times([3],9223372036854775808)=[27670116110564327424];
            above(xs:[I],n:I):[I]=keep(xs,x:x*x>n);
            #above([0,5,9223372036854775807],5)=[5,9223372036854775807];
            twice(n:I):[I]=map(range(n),i:i*2);
            #twice(-3)=[];
            #twice(3)=[0,2,4];
            flags(xs:[I]):[B]=map(xs,x:x==3);
            #flags([2,3])=[false,true];
            effect():I~touch=fold(range(2),0,a,x:a+touch(x));
            #effect()=9223372036854775808~[touch(0)=9223372036854775807,touch(1)=1];
        ''')
        self.assertEqual(interpreter.test(program), 10)
        self.assertEqual(interpreter.test(program, compiled=image(compile_program(program))), 10)
        self.assertEqual(native_build.test_native(program), "10 tests passed")

    def test_corpus(self):
        fixtures = [p.read_text(encoding="utf-8") for d in ("examples", "demo", "tests/fixtures")
                    for p in (ROOT / d).glob("*.ai")]
        program = build(*fixtures, EDGE, arithmetic())
        self.assertEqual(native_build.test_native(program), "252 tests passed")
        self.assertEqual(native_build.test_native(program, vm=True), "252 tests passed")

    def test_native_vm_and_tail_calls(self):
        p = build("""@m;
            even(n:I):B=n==0||odd(n-1);
            odd(n:I):B={n==0=>false;even(n-1)};
            main(n:I):B=!odd(n);
            #main(100000)=true;
            sum(n:I):I=fold(range(n),0,a,i:a+i);
        """)
        self.assertEqual(native_build.test_native(p), "1 tests passed")
        self.assertEqual(native_build.test_native(p, vm=True), "1 tests passed")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "ai-vm.exe" if os.name == "nt" else "ai-vm")
            native_build.build_vm(path)
            app = Path(temp, "app.pyz")
            archive(compile_program(p, "m::sum"), app)
            env = dict(os.environ, PATH="")
            self.assertEqual(subprocess.check_output([path, app, "[10]"], env=env), b"45\n")
            result = subprocess.run([path, app, "[100000000000000000000]", "--limit", "25"],
                                    env=env, capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"instruction limit exceeded", result.stderr)
            app.write_bytes(b"not an archive")
            self.assertNotEqual(subprocess.run([path, app], capture_output=True).returncode, 0)

    def test_executable_and_replay(self):
        program = build('@app;$read(i:I):I;f(i:I):I~read=read(i)+1;')
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / ("run.exe" if os.name == "nt" else "run")
            native_build.build_native(program, "app::f", out)
            native_build.build_native(program, "app::f", out)
            def execute(args, replay, ok):
                result = subprocess.run([out, args, "--replay", json.dumps(replay)], env=dict(os.environ, PATH=""),
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0 if ok else 1, result.stderr)
                return result.stdout
            trace = [["app::read", [1], 2**63 - 1]]
            self.assertEqual(json.loads(execute("[1]", trace, True)), str(2**63))
            for args, steps in [("[true]", trace), ("[2]", trace), ("[1]", []), ("[1]", trace * 2)]:
                execute(args, steps, False)
            # Use a separate fixture: a just-exited executable can still be
            # mapped by the OS, which may reject opening it for writing.
            unrelated = Path(tmp, "unrelated")
            unrelated.write_text("unrelated file")
            with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
                native_build.build_native(program, "app::f", unrelated)
            self.assertEqual(unrelated.read_text(), "unrelated file")
