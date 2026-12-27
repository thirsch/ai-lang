import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

import interpreter
from ai_compiler import build as package, compile_program
from server_host import dispatch
from test_execution import EDGE, ROOT, arithmetic, build
from vm import image


def compiled(program, entry=None):
    return image(json.loads(json.dumps(compile_program(program, entry))))


class Bytecode(unittest.TestCase):
    def test_reference_corpus(self):
        samples = [path.read_text(encoding="utf-8") for folder in ("examples", "demo", "tests/fixtures")
                   for path in sorted((ROOT / folder).glob("*.ai"))]
        program = build(*samples, EDGE, arithmetic())
        self.assertEqual(interpreter.test(program), 252)
        self.assertEqual(interpreter.test(program, compiled=compiled(program)), 252)

    def test_calls_and_loops(self):
        program = build("""@loops;
            f(n:I):I={n==0=>0;1+f(n-1)};
            repeat(n:I):B=case(some(n)){none:false,some(i):i==0||repeat(i-1)};
            inner(n:I):I?=some(fold(range(n),10,s,x:s+div(2,x)?));
            nested():[I]=map(range(3),x:fold(range(x),0,s,y:s+x+y));
            outer():I=10+case(inner(3)){some(n):n,none:1};
            sibling():I={x=4;x}+{x=2;x};
            #outer()=11;
            #sibling()=6;
            #nested()=[0,1,5];
        """)
        code = compiled(program)
        self.assertEqual(interpreter.test(program, compiled=code), 3)
        self.assertEqual(interpreter.run(code, "loops::f", [5000]), 5000)
        self.assertTrue(interpreter.run(code, "loops::repeat", [20000]))

    def test_replay_and_scope(self):
        program = build("""@ports;
            $get(x:I):I?;
            next(n:I):I?~get=get(n);
            f():[I]?~get=some(map(range(3),n:next(n)?));
            other():I=42;
        """)
        code = compiled(program, "ports::f")
        self.assertEqual(set(code.functions), {"ports::f", "ports::next", "ports::get"})
        steps = [["ports::get", [0], {"some": 5}], ["ports::get", [1], {"none": None}]]
        self.assertEqual(interpreter.run(code, "ports::f", [], steps), {"none": None})
        for bad in (steps[:1], steps[::-1], steps + steps):
            with self.assertRaises(ValueError):
                interpreter.run(code, "ports::f", [], bad)
        self.assertEqual(interpreter.run(code, "ports::f", [],
                         ports={"ports::get": lambda n: {"some": n}}), {"some": [0, 1, 2]})

    def test_budget_and_version(self):
        p = build("@m;\nloop():B=loop();\nval():I=1;")
        q = compiled(p)
        with self.assertRaisesRegex(ValueError, "m::loop:2: instruction limit exceeded"):
            interpreter.run(q, "m::loop", [], limit=10000)
        self.assertEqual(interpreter.run(q, "m::val", [], limit=2), 1)
        with self.assertRaisesRegex(ValueError, "limit must be positive"):
            interpreter.run(q, "m::val", [], limit=0)
        with self.assertRaisesRegex(ValueError, "unsupported"):
            image(compile_program(p) | {"format": 999})

    def test_loop_optimizations(self):
        program = build("""@loops;
            f(n:I):I=fold(keep(map(range(n),x:x*2),x:x>n),7,s,x:s-x);
            #f(5)=-7;
            #f(-1)=7;
            d():D=fold([0.1,0.2],0.3,s,x:s+x);
            #d()=0.6;
            all():[I]=map(range(3),x:x*x);
            #all()=[0,1,4];
            sum(n:I):I=fold(range(n),0,a,i:a+i);
            materialize(n:I):[I]=range(n);
            short(n:I):I?=some(fold(range(n),1,s,i:div(s,i)?));
        """)
        code = compiled(program)
        self.assertEqual(interpreter.test(program, compiled=code), 4)
        self.assertEqual(interpreter.run(code, "loops::short", [10**30], limit=50), {"none": None})
        for function in ("loops::sum", "loops::f", "loops::materialize"):
            with self.assertRaisesRegex(ValueError, "instruction limit exceeded"):
                interpreter.run(code, function, [10**30], limit=50)

    def test_inlining_preserves_argument_order(self):
        p = build("""@m;
            $read(i:I):I;
            sub(a:I,b:I):I=a-b;
            swap(a:I,b:I):I=b-a;
            twice(a:I):I=a+a;
            inc(a:I):I=a+1;
            main():[I]~read=[sub(read(1),read(2)),swap(2,7),inc(twice(read(3)))];
            #main()=[-4,5,7]~[read(1)=2,read(2)=6,read(3)=3];
        """)
        q = compiled(p, "m::main")
        self.assertNotIn("m::sub", q.functions)
        self.assertEqual(interpreter.test(p, compiled=q), 1)

    def test_real_website(self):
        p = build(*(path.read_text(encoding="utf-8") for path in (ROOT / "website").glob("*.ai")))
        q = compiled(p, "site::handle")
        for path, method in [("/", "GET"), ("/de", "GET"), ("/run/sum", "POST")]:
            request = dict(method=method, path=path, headers={}, body="[1,2,3]")
            self.assertEqual(dispatch(q, "site::handle", request), dispatch(p, "site::handle", request))

    def test_artifact(self):
        p = build("""@m;
            R{z:D,a:I};
            $load():R;
            main():S~load=json(load().{z:1.75});
            hidden():S="do not bundle";
        """)
        data = compile_program(p, "m::main")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "app.pyz")
            package(data, path)
            before = path.read_bytes()
            package(data, path)
            self.assertEqual(path.read_bytes(), before)
            with ZipFile(path) as archive:
                self.assertNotIn(b"do not bundle", archive.read("program.json"))
                self.assertFalse(any(name.endswith(".ai") for name in archive.namelist()))
            cmd = [sys.executable, "-I", "-S", path, "--replay",
                   '[["m::load",[],{"a":"9223372036854775808","z":"1.0"}]]']
            result = subprocess.check_output(cmd, cwd=temp, text=True)
            self.assertEqual(json.loads(result), '{"z":"1.75","a":"9223372036854775808"}')
            with self.assertRaises(ValueError):
                package(data, Path(temp, "main.ai"))


class Commands(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def cli(self, *args, error=False):
        result = subprocess.run([sys.executable, ROOT / "ai.py", *args], cwd=self.root,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 1 if error else 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_new_project(self):
        self.cli("init")
        self.cli("init", error=True)
        self.assertTrue(json.loads(self.cli("check", "--json").stdout)["ok"])
        self.assertEqual(self.cli("test", "--vm").stdout.strip(), "1 tests passed")
        self.assertEqual(self.cli("run", "--vm").stdout, self.cli("run").stdout)
        self.cli("build")
        output = self.root / "build/app.pyz"
        self.assertTrue(output.is_file())
        (self.root / "main.ai").write_text("@m;f():I=false;")
        self.cli("build", error=True)
        result = subprocess.check_output([sys.executable, "-I", "-S", output], text=True)
        self.assertEqual(json.loads(result), "Hello, ai-lang!")
        self.assertEqual(self.cli("exec", output).stdout, result)
        self.assertIn("limit exceeded", self.cli("exec", output, "--limit", "1", error=True).stderr)
        self.assertIn("invalid ai-lang", self.cli("exec", "main.ai", error=True).stderr)

    def test_diagnostics(self):
        for text, kind, column in [
            ("f():I=false;", "type", 7),
            ("f():I=;", "syntax", 7),
            ("f():I=gett();", "name", 7),
            ("f():I=get();", "effects", 1),
            ("f(x:I,x:I):I=x;", "declaration", 7),
        ]:
            with self.subTest(kind=kind):
                (self.root / "main.ai").write_text("@m;\n$get():I;\n" + text)
                result = self.cli("check", "--json", error=True)
                self.assertEqual(result.stderr, "")
                diagnostic, = json.loads(result.stdout)["diagnostics"]
                self.assertEqual((diagnostic["file"], diagnostic["line"], diagnostic["column"],
                                  diagnostic["kind"]), ("main.ai", 3, column, kind))
                if kind == "name":
                    self.assertIn("did you mean m::get?", diagnostic["message"])
        self.assertIn("^", self.cli("check", error=True).stderr)
