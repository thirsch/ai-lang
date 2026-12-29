"""Compare warm execution only. Parsing, checking and compilation are excluded."""

import platform
import statistics
import timeit
from pathlib import Path

from ai import Project
from ai_compiler import compile_program
from checking import check
from interpreter import run
from language import Program
from vm import image


def main():
    path = Path(__file__).resolve().parents[1] / "benchmarks/workloads.ai"
    program = check(Program(Project([(path, path.read_text(encoding="utf-8"))])))
    data = compile_program(program)
    baseline, code = image(data, optimize=False), image(data)
    print(platform.python_implementation(), platform.python_version(), platform.machine())
    print("Median of 7 warm calls (ms)      tree   plain VM   tuned VM")
    for function, n in [("total", 100000), ("pipeline", 100000), ("calls", 100000), ("fib", 21)]:
        name = "workloads::" + function
        if not run(program, name, [n]) == run(baseline, name, [n]) == run(code, name, [n]):
            raise RuntimeError(f"mismatched result: {name}")
        times = []
        for target in (program, baseline, code):
            samples = timeit.repeat(lambda: run(target, name, [n]), repeat=7, number=1)
            times.append(statistics.median(samples) * 1000)
        print(f"{function + '(' + str(n) + ')':<26} {times[0]:9.3f} {times[1]:10.3f} {times[2]:10.3f}")


if __name__ == "__main__":
    main()
