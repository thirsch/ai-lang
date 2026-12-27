"""Compare process latency, batch throughput and peak resident memory."""
import argparse
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from ai import Project
from checking import check
from interpreter import run
from language import Program
from native_build import build_native, go_tool


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "benchmarks"


def measure(commands, expected, batch, timer):
    samples = {key: [] for key in commands}
    memory = {key: [] for key in commands}
    for i in range(8):
        order = list(commands)
        pivot = i % len(order)
        for key in order[pivot:] + order[:pivot]:
            start = time.perf_counter_ns()
            result = subprocess.check_output(commands[key], timeout=30)
            elapsed = (time.perf_counter_ns() - start) / 1e9
            if json.loads(result) != expected:
                raise RuntimeError(f"{key} returned {result!r}, expected {expected}")
            if i:
                samples[key].append(elapsed)
    if timer:
        # Keep the measurement wrapper out of the elapsed-time samples.
        for _ in range(3):
            for key, command in commands.items():
                proc = subprocess.run([timer, "-f", "%M", *command], check=True,
                                      capture_output=True, timeout=30)
                if json.loads(proc.stdout) != expected:
                    raise RuntimeError(f"{key} returned an incorrect result")
                memory[key].append(int(proc.stderr) / 1024)
    for key, times in samples.items():
        median = statistics.median(times)
        metric = f"{batch / median:.1f} calls/s" if batch else f"{1000 * median:.3f} ms"
        peak = f", {statistics.median(memory[key]):.2f} MiB peak RSS" if timer else ""
        print(f"  {key}: {metric}{peak}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=int, help="calls per process for throughput (default: single call latency)")
    args = parser.parse_args()
    if args.batch is not None and args.batch < 1:
        parser.error("--batch must be positive")
    php = shutil.which("php") or shutil.which(str(ROOT / ".venv/bin/php"))
    if not go_tool():
        raise SystemExit("Go is required to build the native programs.")
    timer = shutil.which("time") if sys.platform == "linux" else None
    if timer and b"GNU Time" not in subprocess.run([timer, "--version"], capture_output=True).stdout:
        timer = None
    program = check(Program(Project((p, p.read_text(encoding="utf-8"))
                                    for p in (SAMPLES / "workloads.ai", SAMPLES / "batch.ai"))))
    print(subprocess.check_output([go_tool(), "version"], text=True).strip())
    print("Python", sys.version.split()[0])
    if php:
        print(subprocess.check_output([php, "-v"], text=True).splitlines()[0])
    print(f"Median of 7 fresh processes, {args.batch or 1} call(s) each")
    with tempfile.TemporaryDirectory() as temp:
        for function, n in [("total", 100000), ("pipeline", 100000), ("calls", 100000), ("fib", 25)]:
            expected = run(program, "workloads::" + function, [n])
            print(f"{function}({n}) = {expected}")
            target = ("batch::" if args.batch else "workloads::") + function
            binary = Path(temp, function)
            build_native(program, target, binary)
            inputs = json.dumps([n, args.batch] if args.batch else [n])
            commands = {"native": [binary, inputs],
                        "python": [sys.executable, SAMPLES / "reference.py", function, inputs]}
            if php:
                commands["php"] = [php, SAMPLES / "reference.php", function, inputs]
            measure(commands, [expected] * args.batch if args.batch else expected, args.batch, timer)


if __name__ == "__main__":
    main()
