import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from ai import Editor, Project, failure
from agent_session import Session
from agent_tools import Analysis
from checking import check
from language import Program
from test_execution import ROOT


class Agent(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "example"
        shutil.copytree(ROOT / "examples", self.project)

    def cli(self, op, *args, data="", ok=True):
        proc = subprocess.run([sys.executable, ROOT / "ai.py", op, self.project, *args, "--json"],
                              input=data, capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0 if ok else 1, (proc.stderr, proc.stdout))
        return json.loads(proc.stdout)

    def test_budget_and_expansion(self):
        ctx = self.cli("ctx", "store::quote", "--budget", "350")
        self.assertEqual(len(ctx["context"].encode()), ctx["used"])
        self.assertEqual(ctx["context"].count("#quote"), 2)
        err = self.cli("ctx", "store::quote", "--budget", str(ctx["used"] - 1), ok=False)
        self.assertEqual(err["diagnostics"][0]["required"], ctx["used"])
        expanded = self.cli("ctx", "store::quote", "--expand", "--budget", "600")
        self.assertEqual(expanded["included"], ["store::quote", "bill::total"])
        self.assertIn("#total", expanded["context"])
        self.assertIn("view::show", expanded["skipped"])
        self.assertLessEqual(expanded["used"], 600)

    def test_impact_across_cycles_templates_and_variants(self):
        p = Project([("lib.ai", "@lib;Maybe[T]=Yes(T)|No;Answer=Maybe[I](Value,Empty);"
                      "a(n:I):Answer={n<2=>Value(n);b(n-1)};b(n:I):Answer=a(n);"),
                     ("main.ai", "@main;f():I=case(lib::a(4)){lib::Value(n):n,lib::Empty:0};"
                      "#f()=1;g():I=7;#g()=7;")])
        a = Analysis(p, check(Program(p)))
        for root in ("lib::Maybe", "lib::Value", "lib::Answer", "lib::b"):
            result = a.impact([root])
            self.assertEqual(result["functions"], ["lib::a", "lib::b", "main::f"])
            self.assertEqual(result["selected"], 1)

    def test_snapshot_and_ordered_replay(self):
        snap = self.root / "snapshot.json"
        snap.write_text(json.dumps(self.cli("snapshot")))
        self.assertEqual(self.cli("test", "--since", snap)["passed"], 0)
        store = self.project / "store.ai"
        store.write_text(store.read_text().replace("ok(140)", "ok(145)"))
        impact = self.cli("impact", "--since", snap)
        self.assertEqual(impact["functions"], ["store::quote", "view::show"])
        self.assertEqual(self.cli("test", "--affected", "bill::total", ok=False)["diagnostics"][0]["actual"],
                         {"ok": 140})
        self.assertEqual(self.cli("test", "--affected", "view::render", "--vm")["passed"], 2)
        self.assertEqual(self.cli("test", "--since", snap, ok=False)["diagnostics"][0]["symbol"], "store::quote")
        (self.project / "view.ai").unlink()
        self.assertEqual(self.cli("impact", "--since", snap)["selected"], 7)
        self.cli("impact", "store::missing", ok=False)
        self.cli("test", "--affected", "store::quote", "--since", snap, ok=False)

    def test_edit_preview_commit_and_stale_write(self):
        store = self.project / "store.ai"
        original = store.read_text().replace("\n", "\r\n").encode()
        store.write_bytes(original)
        target = "store::quote"
        revision = self.cli("ctx", target)["revision"]
        proposal = dict(body='{id==""=>err(bill::Missing(""));bill::total(load(id)?)}',
                        examples=['#quote("")=err(bill::Missing(""));'], revision=revision)
        preview = self.cli("edit", target, data=json.dumps(proposal))
        self.assertEqual(preview["passed"], 5)
        self.assertFalse(preview["written"])
        self.assertEqual(store.read_bytes(), original)
        for invalid in [dict(body="ok(42)"), dict(body="bill::total(load(id)?);oops():I=1"),
                        dict(examples=["#wrong()=1;"]), dict(examples=['#quote("")=ok(0);']),
                        dict(body="bill::total(load(id)?)")]:
            self.cli("edit", target, "--write", data=json.dumps(proposal | invalid), ok=False)
            self.assertEqual(store.read_bytes(), original)
        result = self.cli("edit", target, "--write", data=json.dumps(proposal))
        self.assertTrue(result["written"])
        self.assertEqual(result["candidate"], self.cli("ctx", target)["revision"])
        self.assertEqual(self.cli("test", "--affected", "store::load")["passed"], 5)
        self.assertNotIn(b"\n", store.read_bytes().replace(b"\r\n", b""))
        self.cli("edit", target, "--write", data=json.dumps(proposal), ok=False)

    def test_worker_reuses_code_and_invalidates_inlined_callers(self):
        lib = self.project / "lib.ai"
        lib.write_text("@lib;inc(n:I):I=n+1;")
        (self.project / "app.ai").write_text("@app;f():I=lib::inc(2);#f()=3;")
        s = Session(self.project, Editor, failure, 100000, True)
        s.request(dict(op="test"))
        self.assertGreater(s.request(dict(op="test"))["reusedBytecode"], 0)
        lib.write_text("@lib;inc(n:I):I=n+2;")
        with self.assertRaisesRegex(ValueError, "expected 3, got 4"):
            s.request(dict(op="test"))
        lib.write_text("@lib;inc(n:I):I=n+1;")
        self.assertEqual(s.request(dict(op="test", targets=["lib::inc"]))["passed"], 1)

    def test_patch_uses_whole_tokens_and_preserves_comments(self):
        source = self.project / "x.ai"
        source.write_bytes(b'@x;\r\nf(n:I):I=(n + 11); // keep\r\n#f(1)=12;\r\n')
        s = Session(self.project, Editor, failure, 100000, True)
        ctx = s.request(dict(op="ctx", targets=["x::f"]))
        req = dict(op="edit", targets=["x::f"], write=True, revision=ctx["revision"])
        with self.assertRaisesRegex(ValueError, "found 0"):
            s.request(dict(req, replace=dict(old="1", new="0")))
        s.request(dict(req, replace=dict(old="n+11", new="11+n"), examples=["#f(2)=13;"]))
        self.assertEqual(source.read_bytes(), b'@x;\r\nf(n:I):I=(11+n); // keep\r\n#f(2)=13;\r\n#f(1)=12;\r\n')
        source.write_text("@x;f(n:I):I=n+ // keep\n n;#f(1)=2;")
        for old, reason in [("n+n", "comment"), ("n", "found 2")]:
            with self.assertRaisesRegex(ValueError, reason):
                s.request(dict(op="edit", targets=["x::f"], replace=dict(old=old, new="n*2")))

    def test_stream_keeps_last_good_state(self):
        messages = ["{", dict(op="ctx", id=2, targets=["store::quote"]),
                    dict(op="edit", targets=["store::quote"], body='ok("bad")'),
                    dict(op="edit", targets=["store::quote"], body="ok(2)", write=True),
                    dict(op="test", id=5), dict(op="explain", targets=["store::quote"]), dict(op="lint")]
        raw = "".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in messages)
        rows = subprocess.check_output([sys.executable, ROOT / "ai.py", "agent", self.project],
                                       input=raw, text=True, timeout=15).splitlines()
        replies = list(map(json.loads, rows))
        self.assertEqual([r["ok"] for r in replies], [False, True, False, False, True, True, True])
        self.assertEqual(replies[4]["passed"], 9)
        self.assertEqual(replies[4]["id"], 5)
        self.assertEqual(replies[5]["symbols"]["store::quote"]["effects"], ["store::load"])
        self.assertEqual(len(replies[6]["findings"]), 2)

    def test_fix_never_guesses_or_writes_on_failure(self):
        path = self.project / "x.ai"
        path.write_text("@x;f():I=(42;#f()=42;")
        self.assertEqual(self.cli("fix")["insert"], ")")
        self.assertTrue(self.cli("fix", "--write")["written"])
        self.assertIsNone(self.cli("fix")["insert"])
        for bad in ["@x;f():I=42;#f()=0", "@x;f():I=nope();", "@x;f():I=1+;"]:
            path.write_text(bad)
            self.cli("fix", "--write", ok=False)
            self.assertEqual(path.read_text(), bad)

    def test_no_dependency_edits_or_untested_writes(self):
        (self.project / "ai.json").write_text('{"name":"app","version":"0.1.0","dependencies":{}}')
        subprocess.check_call([sys.executable, ROOT / "ai.py", "add", "std:math", "--project", self.project])
        s = Session(self.project, Editor, failure, 10000, True)
        with self.assertRaisesRegex(ValueError, "local project"):
            s.request(dict(op="edit", targets=["math::abs"], body="x"))
        (self.project / "unused.ai").write_text("@unused;f():I=2;")
        with self.assertRaisesRegex(ValueError, "add a test"):
            s.request(dict(op="edit", targets=["unused::f"], body="3"))
        with self.assertRaisesRegex(ValueError, "instruction limit"):
            s.request(dict(op="edit", targets=["unused::f"], body="f()", examples=["#f()=3;"]))
