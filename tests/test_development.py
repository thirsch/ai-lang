import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import interpreter
import packages
import native_build
from ai import Project
from ai_compiler import compile_program
from checking import check
from language import Program
from test_execution import ROOT, PHP, EDGE, arithmetic, build
from transpiler import transpile
from vm import image


class GenericRecords(unittest.TestCase):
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
                self.assertEqual(subprocess.check_output([PHP, path, "test"]), b"1 tests passed\n")

    def test_invalid_instantiations(self):
        for source in ("Box[T,T]{x:T};", "Box[I]{x:I};", "Box[T]{x:T};Bad=Box[I,S];",
                       "Box[T]{xs:Set[T]};Bad=Box[B];", "Box[T]{x:T};f(x:Box):I=0;",
                       "Box[T]{x:T};A=Box[I];Z=Box[I];f(x:A):Z=x;",
                       "R{x:I};Fake=R[S];", "Box[T]{x:Missing};", "T=A;Box[T]{x:T};"):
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
                                                      "build/cache", "main::main"], cwd=self.app), b"8\n")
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


@unittest.skipUnless(native_build.go_tool(), "native backend requires Go")
class Native(unittest.TestCase):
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
        self.assertEqual(native_build.test_native(build(*fixtures, EDGE, arithmetic())), "252 tests passed")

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
            out.write_text("unrelated file")
            with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
                native_build.build_native(program, "app::f", out)
            self.assertEqual(out.read_text(), "unrelated file")
