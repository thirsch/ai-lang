# Context size

Measured on the six functions under `examples/` with `tiktoken==0.14.0`,
encoding `o200k_base`, on 2026-12-28. Reproduce in the project environment:

```sh
.venv/bin/python -m pip install tiktoken==0.14.0
.venv/bin/python -m tools.measure
```

| Input | Tokens |
|---|---:|
| `CORE.txt` (shared primer) | 577 |
| All three source files concatenated | 481 |
| All functions in compact context format | 472 |
| `store::quote` and required declarations | 129 |
| Single-function contexts, range | 64–141 |
| Single-function contexts, median | 112.5 |

For this edit, `ctx` saves 343 of 472 tokens (73%) over the full compact view.
Including the primer in each request changes the comparison to 706 versus
1,049 tokens (33% saved). These are input lengths on a small example.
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

## Native programs compared with Python and PHP

Run `.venv/bin/python -m tools.compare` with Go installed. PHP is optional.
The script compiles one executable per workload, checks each output against
the interpreter, discards one initial run per implementation, rotates the
execution order and reports the median of seven fresh processes. Timings
include process startup, JSON input and output. Compilation is excluded.

One local run (Linux x86-64, 2026-12-28), in milliseconds:

| Workload | ai-lang via Go 1.27.5 | Python 3.14.4 | PHP 8.5.4 |
|---|---:|---:|---:|
| `total(100000)` | 6.109 | 24.474 | 20.766 |
| `pipeline(100000)` | 13.385 | 28.788 | 31.417 |
| `calls(100000)` | 5.385 | 28.763 | 20.417 |
| `fib(25)` | 10.374 | 37.424 | 22.179 |

The [Python](../benchmarks/reference.py) and [PHP](../benchmarks/reference.php)
implementations use equivalent small-integer inputs and language-specific
loops and collection operations. Process startup is a substantial fraction
of each measurement.

### Throughput and memory

Run `.venv/bin/python -m tools.compare --batch 32` to repeat each workload
32 times in one process. The [batch entry points](../benchmarks/batch.ai)
return all 32 answers for verification. The figures below use the same
machine and versions. Each cell gives **calls per second / peak RSS in MiB**.
Throughput includes one process launch and one JSON round trip per batch.
On Linux with GNU `time`, the script measures peak resident memory separately
as the median of three additional processes per implementation.

| Workload | ai-lang native | Python | PHP |
|---|---:|---:|---:|
| `total(100000)` | 4608.8 / 3.41 | 626.6 / 11.00 | 1001.1 / 17.12 |
| `pipeline(100000)` | 213.2 / 17.14 | 238.1 / 15.66 | 180.9 / 23.10 |
| `calls(100000)` | 4358.1 / 3.54 | 186.8 / 11.05 | 451.6 / 17.10 |
| `fib(25)` | 281.6 / 3.54 | 134.4 / 10.97 | 234.7 / 17.25 |

The native compiler streams the ranges and can inline `increment` inside
the integer reduction. `pipeline` still allocates intermediate lists.
In this sample Python processed more pipelines per second and used less
peak memory than native ai-lang. Run both comparisons on your own hardware;
these four microbenchmarks do not predict application performance.
