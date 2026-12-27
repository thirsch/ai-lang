# Context size

Measured on the six functions under `examples/` with `tiktoken==0.14.0`,
encoding `o200k_base`, on 2026-12-28. Reproduce in the project environment:

```sh
.venv/bin/python -m pip install tiktoken==0.14.0
.venv/bin/python -m tools.measure
```

| Input | Tokens |
|---|---:|
| `CORE.txt` (shared primer) | 548 |
| All three source files concatenated | 481 |
| All functions in compact context format | 472 |
| `store::quote` and required declarations | 129 |
| Single-function contexts, range | 64–141 |
| Single-function contexts, median | 112.5 |

For this edit, `ctx` saves 343 of 472 tokens (73%) over the full compact view.
Including the primer in each request changes the comparison to 677 versus
1,020 tokens (34% saved). These are input lengths on a small example.
The measurement does not establish accuracy, model cost or development speed.

## Execution time

Run `.venv/bin/python -m tools.bench_vm` after setup. The script checks
equal outputs and reports the median of seven warm calls per engine. It
excludes parsing, checking, compilation and process startup.

One local run (Linux x86-64, CPython 3.14.4, 2026-12-28), in milliseconds:

| [Workload](../benchmarks/workloads.ai) | Reference | VM |
|---|---:|---:|
| `total(100000)` | 38.461 | 0.880 |
| `pipeline(100000)` | 88.408 | 6.239 |
| `calls(100000)` | 141.055 | 91.300 |
| `fib(21)` | 52.063 | 55.181 |

`total` uses a specialized reduction. `pipeline` uses specialized map,
filter and reduction operations. `calls` can inline a small increment
function. The recursive Fibonacci workload was slightly slower on the VM.
These small workloads isolate individual implementation choices. Results
vary with hardware, system load and Python version.
