import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from agent_format import Responses, decode, frame
import interpreter
from test_execution import ROOT, build
import toon


class Toon(unittest.TestCase):
    def test_tables_and_quoting(self):
        data = {"rows": [{"a,b": 1, "b": {"n": "01", "z": True}},
                         {"b": {"z": None, "n": "a\nb"}, "a,b": 2}],
                "byId": {"a:b": {"n": 1}, "β": {"n": -1}}}
        expected = ('rows[2]{"a,b",b{n,z}}:\n  1,"01",true\n  2,"a\\nb",null\n'
                    'byId[2:]{n}:\n  "a:b": 1\n  "β": -1')
        self.assertEqual(toon.dumps(data), expected)
        self.assertEqual(toon.loads(expected), data)
        self.assertEqual(toon.dumps(["1e+5", "#x", "a\\b", "\b\f", "🌐", ""]),
                         '[6]: "1e+5","#x","a\\\\b","\\u0008\\u000c",🌐,""')

    def test_nested_and_mixed(self):
        data = [{"events": [{"event": 1}, {"event": 2}], "tags": []},
                {}, [], [1, False, None], [{"key": 12}], {"": {"x": []}},
                [[], {}], {"a}{,": [{"x\ny": 10**120}]}, "\ufeff", "x\u2028y", " a "]
        for value in [data, *data, "true", "-12", "+9", 10**100, 0.0000001]:
            with self.subTest(value=value):
                self.assertEqual(toon.loads(toon.dumps(value)), value)
        for bad in ["[2]: a", "[1]{x,y}:\n  1", "x: 1\nx: 2", "x:\n   y: 1", '"\\q"']:
            with self.assertRaises(ValueError):
                toon.loads(bad)

    def test_stdlib_shared_vectors(self):
        program = build((ROOT / "stdlib/packages/toon/toon.ai").read_text(encoding="utf-8"))
        for suffix, values in [
                ("", []), ("Ints", [0, -42, 10**100]),
                ("", ["🌐", "", "01", "-1", "1e+6", "a,b", "a\nb", "\b\f\t", '"\\', "a:b",
                      "null", "true", "[]", "a b", "a ", "#comment", "2x", "\u2028", "\x00"])]:
            doc = toon.dumps(values)
            self.assertEqual(interpreter.run(program, "toon::encode" + suffix, [values]), doc)
            result = interpreter.run(program, "toon::decode" + suffix, [doc])
            self.assertEqual(interpreter.external(result), interpreter.external({"some": values}))

    def test_auto_minimum_counts_the_actual_frame(self):
        cases = [dict(ok=True, passed=9, impact=None),
                 dict(ok=True, findings=[dict(kind="gap", symbol=f"m::f{i}", line=i) for i in range(50)]),
                 dict(ok=False, diagnostics=[dict(a=True, x="🌐"), dict(a=1, x="a,b")])]
        winners = set()
        for stream in (False, True):
            auto = Responses("auto", stream=stream)
            for value in cases:
                options = {name: frame(value, name, stream) for name in ("json", "grouped", "toon")}
                for text in options.values():
                    self.assertEqual(decode(text), value)
                    if "diagnostics" in value:
                        self.assertIs(type(decode(text)["diagnostics"][1]["a"]), int)
                winner = min(options, key=lambda mode: len(options[mode].encode()))
                winners.add(winner)
                self.assertEqual(auto.render(value), options[winner])
        self.assertEqual(winners, {"json", "toon", "grouped"})

    def test_token_cost_and_ties(self):
        reply = dict(ok=True, passed=9, impact=None)
        with patch("agent_format.cost_function") as factory:
            seen = []

            def measure(text):
                seen.append(text)
                return 1

            factory.return_value = measure
            message = Responses("auto", "o200k_base", True).render(reply)
            factory.assert_called_once_with("o200k_base")
            self.assertEqual(seen, [frame(reply, fmt, True) for fmt in ("json", "grouped", "toon")])
            self.assertEqual(message, seen[0])


class Formats(unittest.TestCase):
    def cli(self, op, *args, data="", status=0):
        result = subprocess.run([sys.executable, ROOT / "ai.py", op, ROOT / "examples", *args],
                                input=data.encode(), capture_output=True, timeout=30)
        self.assertEqual(result.returncode, status, (result.stderr, result.stdout))
        return result.stdout.decode()

    def test_cli_matches_legacy_json(self):
        for op, args in [("ctx", ["store::quote"]), ("impact", ["store::quote"]), ("lint", []),
                         ("test", ["--affected", "store::quote", "--vm"])]:
            original = json.loads(self.cli(op, *args, "--json"))
            for mode in ("toon", "auto", "json"):
                message = self.cli(op, *args, "--format", mode)
                self.assertEqual(decode(message), original)
                if mode == "toon":
                    self.assertTrue(message.startswith("ok: true\n"))
        error = self.cli("ctx", "store::quote", "--budget", "1", "--format", "toon", status=1)
        self.assertEqual(decode(error)["diagnostics"][0]["kind"], "budget")
        self.cli("test", "--format", "auto", "--json", status=2)

    def test_worker_framing_and_recovery(self):
        requests = ['{', '{"op":"lint","id":123456789012345678901234567890}',
                    '{"op":"ctx","id":"a\\nb","targets":["store::quote"]}',
                    '{"op":"test","id":[{"k":"🌐"},{}]}', '{"op":"invalid","id":"error"}']
        data = "\n".join(requests) + "\n"
        baseline = [json.loads(line) for line in self.cli("agent", data=data).splitlines()]
        self.assertEqual([r["ok"] for r in baseline], [False, True, True, True, False])
        for mode in ("toon", "auto", "json"):
            lines = self.cli("agent", "--format", mode, data=data).removesuffix("\n").split("\n")
            self.assertEqual(len(lines), len(requests))
            for expected, line in zip(baseline, lines):
                outer = json.loads(line)
                if mode == "toon":
                    self.assertIn("toon", outer)
                self.assertEqual(decode(line), expected)
