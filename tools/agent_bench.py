"""Verify scripted changes on shared fixtures. Optional o200k_base token accounting."""
import argparse
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from ai import Editor, failure
from agent_session import Session
from native_build import go_tool
from tools.orders import orders, ROOT, SAMPLE


TASKS = (
    ("qty", ">25", 26, "too many units"),
    ("cents", ">10000", 10001, "price limit"),
    ("sku", '=="-"', "-", "reserved sku"),
)


def compact(value):
    return json.dumps(value, separators=(",", ":"))


def edits(field, op, reason):
    go_name = {"sku": "SKU", "qty": "Qty", "cents": "Cents"}[field]
    name = "price" if field == "cents" else field
    return {
        "ai": ("previous=case", f'line.{field}{op}=>err("{reason}");'),
        "py": ("units += qty", f'if {name}{op}:\n            return {{"err": "{reason}"}}\n        '),
        "js": ("const cost =", f'if ({name}{op}) return {{ err: "{reason}" }};\n    '),
        "go": ("cost :=", f'if line.{go_name}{op} {{\n\t\t\treturn map[string]any{{"err": "{reason}"}}\n\t\t}}\n\t\t'),
    }


def compare(count):
    node, go = shutil.which("node"), go_tool()
    if not node or not go:
        raise SystemExit("Install Node.js and Go for the cross-language check")
    base = orders()
    expected = json.loads(subprocess.check_output([sys.executable, SAMPLE / "report.py", compact(base)]))
    totals = {}
    for field, op, invalid, reason in TASKS:
        line = {"sku": "X", "qty": 1, "cents": 10}
        bad = line | {field: invalid}
        batch = compact(base + [[bad], [line, bad], [bad, dict(line, qty=0)]])
        want = expected + [{"err": reason}] * 3
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copyfile(SAMPLE / "orders.ai", root / "orders.ai")
            session = Session(root, Editor, failure, 1000000, True)
            targets = ["orders::add"]
            context = session.request(dict(op="ctx", targets=targets))
            for lang, (anchor, insert) in edits(field, op, reason).items():
                file = root / ("orders.ai" if lang == "ai" else "report." + lang)
                source = (SAMPLE / file.name).read_text(encoding="utf-8")
                if lang == "ai":
                    session.request(dict(op="edit", targets=targets, revision=context["revision"], write=True,
                                         replace=dict(old=anchor, new=insert + anchor)))
                    command = [sys.executable, ROOT / "ai.py", "run", root, "orders::batch", "[" + batch + "]"]
                else:
                    if source.count(anchor) != 1:
                        raise ValueError(f"{lang}: changed fixture")
                    file.write_text(source.replace(anchor, insert + anchor), encoding="utf-8")
                    command = {"go": [go, "run"], "py": [sys.executable], "js": [node]}[lang] + [file, batch]
                result = json.loads(subprocess.check_output(command, timeout=90))
                if result != want:
                    raise ValueError(f"{lang}: failed {field} change")
                row = totals.setdefault(lang, dict(full=count(source), inserted=0, verified=0))
                row["inserted"] += count(insert.strip())
                row["verified"] += len(want)
                if lang == "ai":
                    row["focused"] = count(context["context"])
                    row["primer"] = count((ROOT / "CORE.txt").read_text(encoding="utf-8"))
    return totals


def measure_loop(count, repeats):
    """Same proposal in a fresh CLI versus a long-lived JSON-lines process."""
    data = dict(body='{id==""=>err(bill::Missing(""));bill::total(load(id)?)}',
                examples=['#quote("")=err(bill::Missing(""));'])
    target = "store::quote"
    cli = [sys.executable, ROOT / "ai.py"]
    times = {"fresh": [], "worker": []}
    with subprocess.Popen([*cli, "agent", ROOT], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as worker:
        try:
            for iteration in range(repeats + 1):
                for engine in times:
                    start = time.perf_counter()
                    if engine == "fresh":
                        raw = subprocess.check_output([*cli, "edit", ROOT, target], input=compact(data),
                                                      text=True, timeout=60)
                    else:
                        worker.stdin.write(compact(dict(op="edit", targets=[target], **data)) + "\n")
                        worker.stdin.flush()
                        raw = worker.stdout.readline()
                    elapsed = time.perf_counter() - start
                    result = json.loads(raw)
                    if not result["ok"] or result["passed"] != 5 or result["written"]:
                        raise ValueError(result)
                    if iteration:
                        times[engine].append(elapsed * 1000)
        finally:
            worker.stdin.close()
    return dict(median_ms={key: round(statistics.median(values), 2) for key, values in times.items()},
                proposal=count(compact(data)), selected=result["passed"], total=result["impact"]["total"],
                reused=result["reusedBytecode"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tokens", action="store_true")
    cli.add_argument("--repeat", type=int, default=5)
    args = cli.parse_args()
    if args.repeat < 1:
        cli.error("--repeat must be positive")
    if args.tokens:
        import tiktoken
        enc = tiktoken.get_encoding("o200k_base")

    def count(s):
        return len(enc.encode_ordinary(s)) if args.tokens else len(s.encode())

    print(json.dumps(dict(unit="o200k_base" if args.tokens else "bytes", orders=compare(count),
                          loop=measure_loop(count, args.repeat)), indent=2))
