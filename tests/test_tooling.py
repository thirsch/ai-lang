import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from ai import Project
from ai_compiler import compile_program
from checking import check
import interpreter
from language import Program
from language_server import read_message
import packages
import registry
from test_execution import ROOT, build
from tools.pack_jit import release
from vm import image


def lsp(messages, *args):
    frames = []
    for msg in messages:
        body = json.dumps(dict(jsonrpc="2.0", **msg), ensure_ascii=False).encode()
        frames.append(b"Content-Length: %d\r\nContent-Type: application/vscode-jsonrpc; charset=utf-8\r\n\r\n" %
                      len(body) + body)
    output = subprocess.check_output([sys.executable, ROOT / "ai.py", "lsp", *args],
                                     input=b"".join(frames), timeout=30)
    stream = io.BytesIO(output)
    return list(iter(lambda: read_message(stream), None))


class LanguageServer(unittest.TestCase):
    def test_wire_navigation_unsaved_context_and_recovery(self):
        with tempfile.TemporaryDirectory(prefix="ai lsp ") as folder:
            root = Path(folder).resolve()
            app, lib = root / "app.ai", root / "lib.ai"
            body = '@app;\nmain():I={s="🌐";lib::cost(3)};'
            app.write_text(body, encoding="utf-8")
            lib.write_text("@lib;\ncost(n:I):I=n*2;")
            doc = dict(uri=app.as_uri())
            caret = dict(line=1, character=len('main():I={s="🌐";lib::'.encode("utf-16-le")) // 2)
            at = dict(textDocument=doc, position=caret)
            context = dict(command="ai.context", arguments=["app::main"])

            def change(version, text):
                return dict(method="textDocument/didChange",
                            params=dict(textDocument=dict(doc, version=version), contentChanges=[dict(text=text)]))

            messages = [
                dict(id=1, method="initialize", params=dict(rootUri=root.as_uri())),
                dict(method="initialized"),
                dict(method="textDocument/didOpen", params=dict(textDocument=dict(doc, version=1, text=body))),
                dict(id=2, method="textDocument/definition", params=at),
                dict(id=3, method="textDocument/hover", params=at),
                dict(id=4, method="textDocument/documentSymbol", params=dict(textDocument=doc)),
                change(2, body.split("cost")[0]),
                dict(id=5, method="textDocument/completion", params=at),
                dict(id=6, method="workspace/executeCommand", params=context),
                change(3, body.replace("(3)", "(8)")),
                change(2, "stale"),
                dict(id=7, method="workspace/executeCommand", params=context),
                dict(id=11, method="workspace/executeCommand", params=dict(command="ai.impact", arguments=["lib::cost"])),
                dict(id=12, method="workspace/executeCommand", params=dict(command="ai.explain", arguments=["app::main"])),
                dict(method="textDocument/didClose", params=dict(textDocument=doc)),
                dict(id=8, method="workspace/executeCommand", params=context),
                dict(id=9, method="unknown"),
                dict(id=10, method="shutdown"), dict(method="exit"),
            ]
            events = lsp(messages)
            replies = {e["id"]: e for e in events if "id" in e}
            self.assertIn("ai.context", replies[1]["result"]["capabilities"]["executeCommandProvider"]["commands"])
            self.assertEqual(replies[2]["result"]["uri"], lib.as_uri())
            self.assertEqual(replies[2]["result"]["range"]["start"], {"line": 1, "character": 0})
            self.assertEqual(replies[3]["result"]["contents"]["value"], "cost(n:I):I")
            self.assertEqual(replies[4]["result"][0]["name"], "main")
            self.assertEqual([s["label"] for s in replies[5]["result"]], ["cost"])
            self.assertIn("error", replies[6])
            self.assertIn("lib::cost(8)", replies[7]["result"])
            self.assertEqual(replies[11]["result"]["functions"], ["app::main", "lib::cost"])
            self.assertEqual(replies[12]["result"]["symbols"]["app::main"]["calls"], ["lib::cost"])
            self.assertIn("lib::cost(3)", replies[8]["result"])
            self.assertEqual(replies[9]["error"]["code"], -32601)
            self.assertIsNone(replies[10]["result"])
            changes = [e["params"] for e in events if e.get("method") == "textDocument/publishDiagnostics"]
            self.assertEqual([e["version"] for e in changes], [1, 2, 3])
            self.assertEqual(changes[1]["diagnostics"][0]["code"], "syntax")
            self.assertEqual(changes[2]["diagnostics"], [])
            self.assertEqual(app.read_text(encoding="utf-8"), body)

    def test_utf16_diagnostic_and_shutdown(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "a.ai"
            text = '@a;f():I={s="🌐";%};'
            path.write_text(text, encoding="utf-8")
            events = lsp([dict(id=1, method="initialize"), dict(method="initialized"),
                          dict(id=2, method="shutdown"), dict(method="exit")], folder)
            diagnostic = events[1]["params"]["diagnostics"][0]
            self.assertEqual(diagnostic["range"]["start"]["character"], text.index("%") + 1)

    def test_new_buffer_stays_in_memory(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "scratch.ai"
            doc = dict(uri=path.as_uri(), version=1, text="@scratch;answer():I=42;")
            events = lsp([dict(id=0, method="unknown"), dict(id=1, method="initialize"),
                          dict(method="textDocument/didOpen", params=dict(textDocument=doc)),
                          dict(id=2, method="workspace/executeCommand",
                               params=dict(command="ai.context", arguments=["scratch::answer"])),
                          dict(id=3, method="shutdown"), dict(method="exit")], folder)
            self.assertEqual(events[0]["error"]["code"], -32002)
            self.assertIn("answer():I=42;", events[-2]["result"])
            self.assertFalse(path.exists())


class Debugger(unittest.TestCase):
    def debug(self, source, entry, args, commands, *options):
        return subprocess.run([sys.executable, ROOT / "ai.py", "debug", ROOT / source,
                               entry, args, *options], input=commands, capture_output=True,
                              text=True, timeout=15)

    def test_break_locals_and_stack(self):
        p = self.debug("samples/orders", "orders::report", '[[{"sku":"x","qty":2,"cents":9}]]',
                       "where\nlocals\nnext\nprint cost\nfinish\ncontinue\n", "-b", "orders:11")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("#1 orders::report", p.stderr)
        self.assertIn('"previous": 0', p.stderr)
        self.assertIn("(ai) 18", p.stderr)
        self.assertEqual(json.loads(p.stdout)["ok"]["cents"], 18)

    def test_debug_keeps_port_order_and_checks_unused_steps(self):
        step = ["store::load", ["a"], {"ok": [{"qty": 2, "cents": 70}]}]
        for steps, error in [([step], ""), ([], "unexpected port call"), ([step, step], "unused replay step")]:
            p = self.debug("examples", "store::quote", '["a"]', "step\nwhere\ncontinue\n",
                           "--replay", json.dumps(steps), "-b", "bill::total")
            if error:
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(error, p.stderr)
            else:
                self.assertEqual(json.loads(p.stdout), {"ok": 140})
                self.assertIn("bill::total:", p.stderr)
                self.assertIn("store::quote:", p.stderr)
        p = self.debug("hello", "hello::greet", '["A"]', "quit\n")
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        p = self.debug("hello", "hello::greet", '["A"]', "", "-b", "hello:999")
        self.assertIn("unknown breakpoint", p.stderr)


class OptimizedVM(unittest.TestCase):
    def test_mapped_sums_and_exact_budgets(self):
        program = build("""@m;
          shift(n:I,k:I):I=fold(range(n),7,s,x:s+(x-k));
          sum(xs:[I]):I=fold(xs,0,s,x:s+x*x);
          dec(xs:[D]):D=fold(xs,1.0,s,x:s+x*0.25);
          $touch(x:I):I;
          ports():I~touch=fold(range(2),0,s,x:s+touch(x));
          #ports()=7~[touch(0)=3,touch(1)=4];
          depends():I=fold([1,2],1,s,x:s+x*s);
          #depends()=6;
        """)
        data = compile_program(program)
        plain, fast = image(data, optimize=False), image(data)
        for name in ("shift", "sum"):
            self.assertIn("mapped_sum", [i[0] for i in fast.functions["m::"+name].body])
        for name in ("ports", "depends"):
            self.assertNotIn("mapped_sum", [i[0] for i in fast.functions["m::"+name].body])
        self.assertEqual(interpreter.test(program, compiled=fast), 2)
        for key, args in [("shift", [6, 8]), ("shift", [-1, 42]), ("sum", [[2**75, -7, 0]]),
                          ("sum", [[]]), ("dec", [["2.0", "-1.0"]])]:
            expected = interpreter.run(program, "m::"+key, args)
            self.assertEqual(interpreter.run(fast, "m::"+key, args), expected)
            for limit in range(1, 64):
                def result(target):
                    try:
                        return interpreter.run(target, "m::"+key, args, limit=limit)
                    except ValueError as exc:
                        return str(exc)
                self.assertEqual(result(plain), result(fast))
        with self.assertRaisesRegex(ValueError, "instruction limit exceeded"):
            interpreter.run(fast, "m::shift", [10**40, 4], limit=20)


class Catalog(unittest.TestCase):
    def test_website_registry_can_restore_an_offline_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            release(base / "site.zip", "catalog-test")
            with ZipFile(base / "site.zip") as archive:
                archive.extractall(base)
            catalog = str(base / "public/registry")
            entries = registry.index(catalog)
            self.assertEqual(set(entries), {name + "@0.1.0" for name in
                                           ("math", "lists", "dates", "orders", "stats", "text", "inventory",
                                            "validation", "time", "json", "csv", "files", "http", "toon")})
            app = base / "consumer"
            app.mkdir()
            packages.init(app)
            for spec in entries:
                packages.change(app, "add", spec, catalog)
            lock = (app / "ai.lock").read_bytes()
            shutil.rmtree(app / ".ai-cache")
            packages.change(app, "fetch", base=catalog)
            self.assertEqual((app / "ai.lock").read_bytes(), lock)
            shutil.rmtree(catalog)
            program = check(Program(Project(packages.sources(app))))
            self.assertEqual(interpreter.test(program), 134)
