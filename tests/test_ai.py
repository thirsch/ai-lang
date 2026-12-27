import re
import unittest
from pathlib import Path

from ai import PARSER, Project


ROOT = Path(__file__).resolve().parents[1]


def project(*sources):
    return Project(enumerate(sources))


class ContextTests(unittest.TestCase):
    def test_documentation(self):
        spec = (ROOT / "SPEC.md").read_text(encoding="utf-8")
        for snippet in re.findall(r"```ai\n(.*?)```", spec, re.S):
            project(snippet)
        for fragment in re.findall(r"^\| `([^`]+;)` \|", spec, re.M):
            # Some rows are deliberately ill-typed; all must parse.
            PARSER.parse("@test;" + fragment, start="program")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        bill = (ROOT / "examples/bill.ai").read_text(encoding="utf-8")
        for snippet in re.findall(r"```ai\n(.*?)```", readme, re.S):
            project(bill, snippet)

    def test_examples(self):
        examples = Project((p, p.read_text(encoding="utf-8"))
                           for p in (ROOT / "examples").glob("*.ai"))
        for key, decl in examples.symbols.items():
            if decl.data == "function":
                PARSER.parse(examples.context([key]), start="context")
        ctx = examples.context(["store::quote"])
        self.assertIn("total(xs:[Line]):I!Fault;", ctx)
        self.assertIn("$load(id:S):[bill::Line]!bill::Fault;", ctx)
        self.assertIn("Fault=Empty|Invalid(Line)|Missing(S);", ctx)
        self.assertEqual(ctx.count("#quote"), 2)
        for unrelated in ("@view", "#total", "cost", "fold"):
            self.assertNotIn(unrelated, ctx)

    def test_recursion_and_multiple_targets(self):
        p = project("@m;f(n:I):I={n==0=>0;g(n-1)};g(n:I):I=f(n);")
        self.assertEqual(p.context(["m::g"]), "@m;\nf(n:I):I;\ng(n:I):I=f(n);\n")
        self.assertEqual(p.context(["m::g", "m::f", "m::g"]),
                         "@m;\nf(n:I):I={n==0=>0;g(n-1)};\ng(n:I):I=f(n);\n")

    def test_transitive_types_and_effects(self):
        p = project("@z;f():I~a::read=a::g().x.n;",
                    "@a;T{x:U};U{n:I};$read():I;g():T~read=T{x:U{n:read()}};")
        self.assertEqual(p.context(["z::f"]),
                         "@a;\nT{x:U};\nU{n:I};\n$read():I;\ng():T~read;\n"
                         "@z;\nf():I~a::read=a::g().x.n;\n")

    def test_minification(self):
        p = project('@m; // skip\n f( ) : S = "x // y" ++ "\\n";')
        self.assertEqual(p.context(["m::f"]), '@m;\nf():S="x // y"++"\\n";\n')

    def test_more_expressions(self):
        p = project("""@m;
            f(xs:[I]):[I]={ys=keep(xs,x:x>=0);map(ys,y:y*2)};
            h(xs:[I]):I?=some(-at(xs,0)?);
            #h([])=none();
            g(x:I?):B=case(x){some(n):!(n<1)&&n!=3,none:false};
        """)
        p.context(["m::f", "m::h", "m::g"])

    def test_reject_invalid_sources(self):
        for source in (
            "@m;f():I=1", "@m;f():I;", "@m;f():I=nope();", "@m;T=Tag;U=Tag;",
            "@m;$p():I~p;", "@m;f():B=1<2<3;", "@m;v(x:X):I=1;",
            "@m;f():I=01;", "@m;#g()=0;", "@m;f():I=1;f():I=2;",
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                project(source)
        with self.assertRaises(ValueError):
            project("@m;", "@m;")


if __name__ == "__main__":
    unittest.main()
