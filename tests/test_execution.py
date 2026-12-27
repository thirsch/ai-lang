import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import interpreter
from ai import Project
from checking import check
from language import Program
from transpiler import transpile


ROOT = Path(__file__).resolve().parents[1]
PHP = shutil.which("php") or shutil.which(str(ROOT / ".venv/bin/php"))


def build(*sources):
    return check(Program(Project(enumerate(sources))))


def examples():
    return build(*(p.read_text(encoding="utf-8") for p in sorted((ROOT / "examples").glob("*.ai"))))


EDGE = r'''@edge;
Node=Leaf(I)|Branch([Node]);
Box{value:I};
weight(n:Node):I=case(n){Leaf(i):i,Branch(xs):fold(xs,0,s,x:s+weight(x))};
#weight(Branch([Leaf(3),Branch([Leaf(-4)])]))=-1;
abs(n:I):I={n<0=>-n;n};
factorial(n:I):I={n<2=>1;n*factorial(n-1)};
#factorial(40)=815915283247897734345611269596115894272000000000;
distance(x:I,y:I):I={d=x-y;abs(d)};
#distance(-3,10)=13;
block():I={x=2;{false=>0;true=>x;0}+3};
#block()=5;
lazy():B=false&&lazy()||true;
#lazy()=true;
quot(xs:[I]):I?=some(fold(xs,8,a,x:div(a,x)?));
#quot([2,0,1])=none();
#quot([-3])=some(-2);
rem(x:I,y:I):I?=mod(x,y);
#rem(-7,3)=some(-1);
#rem(1,0)=none();
format(n:I):S=join(map(keep(range(n),x:x>=2),x:str(x*x)),",");
#format(5)="4,9,16";
#format(-1)="";
text():S="🌐\n'\\$"++str(len("🍀é\n"));
#text()="🌐\n'\\$4";
equal(x:S,y:S):B=x==y;
#equal("01","1")=false;
chain(xs:[Box]):I?=some(at(xs,0)?.value);
#chain([])=none();
#chain([Box{value:3}])=some(3);
first(xs:[I]):I=case(at(xs,0)){some(n):n,none:0};
#first([])=0;
later():[Box]={xs=[];ys=map(xs,x:x.value);xs++[Box{value:len(ys)}]};
#later()=[Box{value:0}];
both():B=!(2*3+4!=10)&&[Box{value:1}]==[Box{value:1}];
#both()=true;
$get(n:I):I?;
sequence():I?~get=some(get(1)?+get(2)?*get(3)?);
#sequence()=some(14)~[get(1)=some(2),get(2)=some(3),get(3)=some(4)];
#sequence()=none()~[get(1)=some(2),get(2)=none()];
collect():[I]?~get=some(map(range(3),i:get(i)?));
#collect()=none()~[get(0)=none()];
skip():B~get=true||get(0)==some(2);
#skip()=true;
even(x:I):B={x==0=>true;odd(x-1)};
odd(x:I):B={x==0=>false;even(x-1)};
#even(10)=true;
'''


def arithmetic():
    lines = ["@numbers;", "calc(x:I,y:I):[I]=[x+y,x-y,x*y,-x];",
             "ratio(x:I,y:I):[I?]=[div(x,y),mod(x,y)];",
             "cmp(x:I,y:I):[B]=[x<y,x>=y,x==y];"]
    values = [0, -1, 3, 2**63 - 1, -(2**63), 2**63, 10**32 + 3, -(10**34 + 9)]
    for x in values:
        for y in values:
            lines.append(f"#calc({x},{y})=[{x+y},{x-y},{x*y},{-x}];")
            lines.append(f"#cmp({x},{y})=[{x<y},{x>=y},{x==y}];".lower())
            if y:
                q = (abs(x) // abs(y)) * (-1 if (x < 0) != (y < 0) else 1)
                lines.append(f"#ratio({x},{y})=[some({q}),some({x-y*q})];")
    return "\n".join(lines)


class Types(unittest.TestCase):
    def test_spec(self):
        spec = (ROOT / "SPEC.md").read_text(encoding="utf-8")
        for snippet in re.findall(r"```ai\n(.*?)```", spec, re.S):
            interpreter.test(build(snippet))
        for snippet, expected in re.findall(r"^\| `([^`]+;)` \| (.*) \|", spec, re.M):
            if expected.startswith("static error"):
                with self.assertRaises(ValueError):
                    build("@m;" + snippet)
            else:
                interpreter.test(build("@m;" + snippet + "#f()=" + expected.split("`")[1] + ";"))

    def test_rejections(self):
        for invalid in (
            "f():I=true;", "f(x:I,x:B):I=x;", "f():I=missing;",
            "f():I=len([]);", "f():B=none()==none();", "f():[I]=[1,false];",
            "f():I=len(3);", "f():I=1++2;", "f():S=str(1,2);",
            "f(x:I):I={x=3;x};", "f(x:I):I=fold([1],0,x,y:x+y);",
            "f():I={1=>2;3};", "f():I={true=>true;2};",
            "T=A;f(x:A):T=x;", "T=A;f():T=T;", "T=A;f():T=A(1);",
            "T=A(I);f():T=A;", "T=A(I);f(x:T):I=case(x){A:1};",
            "T=A|Bbb;f(x:T):I=case(x){A:1,A:2};",
            "T{x:I,y:I};f():T=T{y:1,x:2};", "T{x:I,x:I};",
            "T{x:I};f(t:T):B=t.x;", "T{x:I};f(t:T):I=t.y;",
            "T{x:I};U{x:I};f(t:T):U=t;", "f():I=none()?;",
            "f(x:I!S):I!I=ok(x?);", "f(x:I?):I!S=ok(x?);",
            "f():I=1;#f()=1+0;", "f():I=1;#f()=true;",
            "f():I=1;#f()=1~[f()=1];", "$p():I;f():I~p=p();#f()=1~[p()=true];",
            "$p():I;f():I~p=g();g():I~p=f();", "$p():I;f():I~p,p=p();",
            "$p():I;f():I~p=p();g():I=f();", "f():I~f=f();",
        ):
            with self.subTest(source=invalid), self.assertRaises(ValueError):
                build("@m;" + invalid)

    def test_recursive_effects(self):
        build("@a;$p():I;f():I~p=b::g();", "@b;g():I~a::p={true=>a::p();a::f()};")


class Execution(unittest.TestCase):
    def test_interpreter(self):
        self.assertEqual(interpreter.test(examples()), 9)
        self.assertGreater(interpreter.test(build(EDGE, arithmetic())), 200)

    def test_interpreter_host(self):
        p = examples()
        def load(key):
            return {"ok": [{"qty": len(key), "cents": 10}]}
        self.assertEqual(interpreter.run(p, "view::show", ["abc"], ports={"store::load": load}), "30 ct")
        for args in ([True], [{}], ["abc", "xyz"], []):
            with self.assertRaises(ValueError):
                interpreter.run(p, "view::show", args, ports={"store::load": load})
        with self.assertRaises(ValueError):
            interpreter.run(p, "view::show", ["x"], ports={"store::load": lambda _: {"ok": 1}})

    def test_failures(self):
        for case in ("#f()=1;", "#f()=2~[p(1)=1];", "#f()=1~[p(2)=1];",
                     "#f()=1~[p(1)=1,p(2)=2];"):
            p = build("@m;$p(x:I):I;f():I~p=p(1);" + case)
            with self.assertRaisesRegex(ValueError, "m::f:1"):
                interpreter.test(p)
            if PHP:
                with tempfile.TemporaryDirectory() as temp:
                    path = Path(temp, "failed.php")
                    path.write_text(transpile(p, cli=True), encoding="utf-8")
                    result = subprocess.run([PHP, path, "test"], text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("m::f:1", result.stderr)

    def test_invalid_cli_source(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "bad.ai")
            path.write_text("@bad;\nf():I=false;", encoding="utf-8")
            for operation in (["check", path], ["run", path, "bad::f"],
                              ["test", path], ["transpile", path]):
                result = subprocess.run([sys.executable, ROOT / "ai.py", *operation],
                                        text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("bad::f:2", result.stderr)

    @unittest.skipUnless(PHP, "requires PHP CLI")
    def test_transpiled_programs(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "program.php")
            for p in (examples(), build(EDGE, arithmetic())):
                path.write_text(transpile(p, cli=True), encoding="utf-8")
                subprocess.run([PHP, "-l", path], check=True, capture_output=True)
                result = subprocess.run([PHP, path, "test"], text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.stdout.strip(), f"{len(p.tests)} tests passed")

    @unittest.skipUnless(PHP, "requires PHP CLI")
    def test_cli_and_php_host(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "app.php")
            cli = [sys.executable, ROOT / "ai.py"]
            subprocess.run([*cli, "transpile", ROOT / "examples", "--cli", "-o", path], check=True)
            args = ["store::quote", '["a"]', "--replay",
                    '[["store::load",["a"],{"ok":[{"qty":5,"cents":100}]}]]']
            for cmd in ([*cli, "run", ROOT / "examples"], [PHP, path, "run"]):
                result = subprocess.check_output([*cmd, *args])
                self.assertEqual(json.loads(result), {"ok": 500})
            host = r'''require $argv[1];
                echo AiLang\run('view::show', ['abc'], [
                    'store::load' => fn($id) => ['ok' => [['cents'=>10, 'qty'=>strlen($id)]]]
                ]);'''
            self.assertEqual(subprocess.check_output([PHP, "-r", host, path]), b"30 ct")

    def test_library_structure(self):
        source = transpile(examples())
        self.assertIn("function cost(array $x): array", source)
        self.assertIn("function show(string $id, callable $load): string", source)
        self.assertIn("foreach ($xs as $x)", source)
        self.assertIn("function multiply(", source)
        for unrelated in ("$t1", "const TESTS", "SIGNATURES", "function invoke(",
                          "function replay(", "function decode(", "function main(",
                          "function quotient(", "function ai_at(", "$argv", "json_decode"):
            self.assertNotIn(unrelated, source)
        native = transpile(examples(), native_int=True)
        self.assertIn("return ['ok' => $x['qty'] * $x['cents']];", native)
        self.assertNotIn("namespace AiLang;", native)
        self.assertNotIn("function add(", native)
        text = transpile(build('@m;f(xs:[S]):S=join(xs,".");'))
        self.assertEqual(text.count("function "), 1)
        self.assertIn("return \\implode('.', $xs);", text)
        with self.assertRaisesRegex(ValueError, "outside PHP int range"):
            transpile(build("@m;f():I=9223372036854775808;"), native_int=True)

    @unittest.skipUnless(PHP, "requires PHP CLI")
    def test_direct_library(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "app.php")
            for native in (False, True):
                cmd = [sys.executable, ROOT / "ai.py", "transpile", ROOT / "examples", "-o", path]
                subprocess.run(cmd + (["--native-int"] if native else []), check=True)
                subprocess.run([PHP, "-l", path], check=True, capture_output=True)
                host = r'''require $argv[1];
                    $load = fn(string $id) => ['ok' => [['qty' => strlen($id), 'cents' => 10]]];
                    echo json_encode([
                        AiLang\bill\total([['qty' => 2, 'cents' => 70]]),
                        AiLang\bill\total([]),
                        AiLang\view\show('abc', $load),
                    ]);'''
                result = subprocess.check_output([PHP, "-r", host, path])
                self.assertEqual(json.loads(result), [{"ok": 140}, {"err": {"bill::Empty": None}}, "30 ct"])
                if not native:
                    big = r'''require $argv[1];
                        echo AiLang\bill\cost(['qty'=>PHP_INT_MAX, 'cents'=>2])['ok'];'''
                    self.assertEqual(subprocess.check_output([PHP, "-r", big, path]), b"18446744073709551614")

    @unittest.skipUnless(PHP, "requires PHP CLI")
    def test_lowering(self):
        p = build(r'''@m;
            $a(x:I):I;
            $z(x:I):I?;
            order(a:I):I?~z,a=some(a(1)+z(a)?);
            #order(2)=none()~[a(1)=3,z(2)=none()];
            #order(2)=some(7)~[a(1)=3,z(2)=some(4)];
            guard(b:B):B?~z=some(b&&z(1)?>0);
            #guard(false)=some(false);
            #guard(true)=none()~[z(1)=none()];
            #guard(true)=some(true)~[z(1)=some(3)];
            nested(x:I):I={v={x<0=>-x;x};(v+2)*(3-v)};
            #nested(-5)=-14;
            switch(this:I):I=this;
            #switch(1)=1;
            doIt(n:I):I=n;
            doit(n:I):I=n+1;
            #doIt(1)=1;
            #doit(1)=2;
            pieces(xs:[I?]):[I]=map(xs,x:case(x){some(n):n,none:0});
            #pieces([none(),some(4)])=[0,4];
            values():[I?]=[div(1,0),mod(-4,3),at(range(2),0)];
            #values()=[none(),some(-1),some(0)];
            escape():S="a\n$money\\'\"";
            #escape()="a\n$money\\'\"";
        ''')
        expected = interpreter.test(p)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "app.php")
            for native in (False, True):
                path.write_text(transpile(p, cli=True, native_int=native), encoding="utf-8")
                result = subprocess.run([PHP, path, "test"], text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.stdout.strip(), f"{expected} tests passed")
