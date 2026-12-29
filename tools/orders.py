"""Check equivalent order reports across processes, then measure end-to-end latency."""
import argparse
import json
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from ai import Project
from ai_compiler import build, compile_program
from checking import check
from language import Program
from native_build import build_native, build_vm, go_tool
from packages import sources


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples/orders"


def orders():
    rng = random.Random(42)
    batch = [[], [dict(sku="", qty=1, cents=0), dict(sku="X", qty=-2, cents=0)],
             [dict(sku="X", qty=0, cents=10)], [dict(sku="A", qty=1, cents=-1)]]
    for _ in range(32):
        batch.append([dict(sku=rng.choice(["A", "B", "01", "🌐", "__proto__"]),
                           qty=rng.randint(1, 25), cents=rng.randint(0, 10000))
                      for _ in range(12)])
    return batch


def compare(repeats):
    node = shutil.which("node")
    if not node:
        raise SystemExit("Install Node.js for the JavaScript comparison")
    batch = orders()
    data = json.dumps(batch, separators=(",", ":"))
    program = check(Program(Project(sources(SAMPLE))))
    entry = "orders::batch"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        pyz = path / "orders.pyz"
        build(compile_program(program, entry), pyz)
        commands = {
            "Python": [sys.executable, SAMPLE / "report.py", data],
            "JavaScript": [node, SAMPLE / "report.js", data],
            "ai-lang source": [sys.executable, ROOT / "ai.py", "run", SAMPLE, entry, f"[{data}]"],
            "Python VM": [sys.executable, pyz, f"[{data}]"],
        }
        if go_tool():
            suffix = ".exe" if os.name == "nt" else ""
            app, vm = path / ("orders" + suffix), path / ("vm" + suffix)
            build_native(program, entry, app)
            build_vm(vm)
            commands.update({"native": [app, f"[{data}]"], "native VM": [vm, pyz, f"[{data}]"]})
        print(f"{len(batch)} orders, {sum(map(len, batch))} lines; median of {repeats} process runs")
        reference = None
        for label, command in commands.items():
            samples = []
            for _ in range(repeats):
                start = time.perf_counter()
                raw = subprocess.check_output(command, timeout=45, env=dict(os.environ, PYTHONUTF8="1"))
                samples.append(time.perf_counter() - start)
                result = json.loads(raw)
                if reference is None:
                    reference = result
                if result != reference:
                    raise ValueError(f"{label} returned a different report")
            print(f"{label:16} {statistics.median(samples)*1000:8.2f} ms  OK")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--repeat", type=int, default=5)
    args = cli.parse_args()
    if args.repeat < 1:
        cli.error("--repeat must be positive")
    compare(args.repeat)
