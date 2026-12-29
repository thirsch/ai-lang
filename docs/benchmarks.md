# Context size

Measured on the six functions under `examples/` with `tiktoken==0.14.0`,
encoding `o200k_base`, on 2026-12-28. Reproduce in the project environment:

```sh
.venv/bin/python -m pip install tiktoken==0.14.0
.venv/bin/python -m tools.measure
```

| Input | Tokens |
|---|---:|
| `CORE.txt` (shared primer) | 622 |
| All three source files concatenated | 481 |
| All functions in compact context format | 472 |
| `store::quote` and required declarations | 129 |
| Single-function contexts, range | 64–141 |
| Single-function contexts, median | 112.5 |

For this edit, `ctx` saves 343 of 472 tokens (73%) over the full compact view.
Including the primer in each request changes the comparison to 751 versus
1,094 tokens (31% saved). These are input lengths on a small example.
The measurement does not establish accuracy, model cost or development speed.

## Response costs in 0.7.0

```sh
.venv/bin/python -m tools.format_bench --encoding o200k_base
.venv/bin/python -m tools.format_bench
```

Full CLI replies in `o200k_base` tokens, using `tiktoken==0.14.0` and
CPython 3.14 on Linux. Each command runs once in JSON mode; the benchmark
checks that all three representations decode to that same result. All
counts include the final LF. The last column times `auto` rendering and
selection with a warm tokenizer (median of five batches of 100, excluding
CLI startup, compilation, tests and I/O).

| Reply | Compact JSON | Grouped JSON | TOON | Auto, µs |
|---|---:|---:|---:|---:|
| `lint .` (27 findings) | 484 | **262** | 355 | 407 |
| `impact examples store::quote` | **93** | 100 | 107 | 245 |
| `test examples` | **13** | 20 | 13 | 47 |
| `ctx examples store::quote` | **213** | 221 | 215 | 159 |

Grouping the repeated finding kind saved 222 tokens (46%) compared with
compact JSON. TOON saved 129 (27%). For the other three replies, grouping
adds an empty schema. `test` ties on tokens; its TOON representation uses
32 UTF-8 bytes versus 37 for compact JSON. The `/line` rows in the tool
apply worker framing to the same payload: the TOON test reply grows to
45 bytes and 16 tokens. Real worker requests may add fields such as `id`.
The default run reports bytes. Context metadata, revision hashes and
measurements can change with the checkout. These figures describe reply
length, not model accuracy or total task cost.

To check the encoder against the upstream working draft, clone
[`toon-format/spec` at v4.4.0](https://github.com/toon-format/spec/tree/v4.4.0)
outside the project and add `--spec /path/to/spec`. The tool checks all
160 encoder fixtures and reads back the 138 cases without custom options.
The included reader targets canonical CLI output only.

## Agent verification in 0.6.0

Run `python -m tools.agent_bench --tokens` after installing the tokenizer
above, with Node.js and Go available. Omit `--tokens` for offline UTF-8 byte
counts. The script works in temporary directories. It first checks three
independent edits to the order report: limit quantity to 25, limit unit price
to 10,000 cents, or reserve SKU `-`. Each implementation must preserve the
original 36 reports and return the expected error for three new orders per
change. Inputs fit the common safe integer range.

| Implementation | Full file, tokens | Inserted code across three changes, tokens | Verified reports |
|---|---:|---:|---:|
| ai-lang | 444 | 34 | 117 |
| Python | 190 | 44 | 117 |
| JavaScript | 163 | 47 | 117 |
| Go | 332 | 71 | 117 |

`ai ctx samples/orders orders::add` costs 174 tokens, including types and
one example. The full ai-lang file includes six inline tests; the other
files rely on the shared runner. The language primer adds 622 tokens when
needed. Insertions count each new source fragment after trimming its outer
whitespace. They exclude unchanged anchors, prompts and JSON framing.
These are scripted edits with known solutions. No model generated patches,
so no conclusions follow about model retries, quality or billing.

The second check previews the [empty-ID edit](ai-workflow.md) at the
repository root. On Linux x86-64, CPython 3.14.4, 2026-12-29, one local
run measured **501.23 ms** for a fresh `ai edit` process and **60.04 ms**
per request through `ai agent` (median of five after one warm-up each).
The worker reused 127 bytecode bodies. Both paths checked the same
43-token JSON proposal and ran five of 191 examples including the new one.
Times include request/response transport. The fresh process also pays for
startup and parsing the original project. Timing varies by machine and load.

## Execution time

Run `.venv/bin/python -m tools.bench_vm` after setup. The script checks
equal outputs and reports the median of seven warm calls per engine. It
excludes parsing, checking, compilation and process startup.

One local run (Linux x86-64, CPython 3.14.4, 2026-12-29), in milliseconds.
The two VM columns use identical bytecode with mapped sums disabled and enabled.

| [Workload](../benchmarks/workloads.ai) | Reference | Plain VM | Tuned VM |
|---|---:|---:|---:|
| `total(100000)` | 40.745 | 0.885 | 0.905 |
| `pipeline(100000)` | 96.582 | 6.826 | 5.177 |
| `calls(100000)` | 135.804 | 90.675 | 2.593 |
| `fib(21)` | 55.306 | 58.369 | 58.869 |

`total` uses a specialized reduction. `pipeline` uses specialized map,
filter and reduction operations. `calls` can inline a small increment
function. Only `calls` matches the new optimization: an integer fold
adds a simple arithmetic expression for each element. The budgeted VM
uses the original instructions. Differences on the other rows reflect
measurement noise. Recursive Fibonacci was slightly slower on the VM.
These small workloads isolate individual implementation choices. Results
vary with hardware, system load and Python version.

## Order reporting

Run `python -m tools.orders` with Node.js on `PATH`. Go enables the two
native paths. The [example](../samples/orders/) validates quantities and
prices, accumulates cents by SKU and returns the first error per order.
The script checks every result against Python across 36 orders (388 lines),
including repeated keys, Unicode, empty orders and invalid values. The
generated amounts fit within JavaScript's safe integer range.

One Linux x86-64 run on 2026-12-29 (median of five new processes, including
startup and JSON I/O, excluding builds): Python 25.45 ms, Node.js 122.23 ms,
ai-lang source 244.63 ms, Python VM 75.08 ms, native 27.95 ms, native VM
18.85 ms. The source command also parses and checks the module. This
measures a small batch on one host. It does not predict sustained throughput.

## Native programs compared with Python and PHP

Run `.venv/bin/python -m tools.compare --vm` with Go installed. PHP is optional.
The script compiles one executable per workload, checks each output against
the interpreter, discards one initial run per implementation, rotates the
execution order and reports the median of seven fresh processes. Timings
include process startup, JSON input and output. Compilation is excluded.

One local run (Linux x86-64, 2026-12-28), in **milliseconds / peak RSS in MiB**.
The native executable and native VM used Go 1.27.5; both Python columns
used CPython 3.14.4. The PHP CLI was 8.5.4.

| Workload | Native | Native VM | Python VM | Python | PHP |
|---|---:|---:|---:|---:|---:|
| `total(100000)` | 17.988 / 3.41 | 38.326 / 5.26 | 232.225 / 16.65 | 49.783 / 11.02 | 56.784 / 17.18 |
| `pipeline(100000)` | 16.972 / 3.41 | 226.305 / 13.39 | 110.090 / 20.90 | 51.511 / 15.27 | 86.259 / 23.10 |
| `calls(100000)` | 5.459 / 3.41 | 36.672 / 6.14 | 176.823 / 16.63 | 32.291 / 11.00 | 23.403 / 17.14 |
| `fib(25)` | 56.483 / 3.41 | 448.854 / 9.47 | 692.398 / 16.65 | 60.916 / 11.07 | 97.535 / 17.10 |

The [Python](../benchmarks/reference.py) and [PHP](../benchmarks/reference.php)
implementations use equivalent small-integer inputs and language-specific
loops and collection operations. Process startup is a substantial fraction
of each measurement. The native VM used less memory than the Python VM
in these runs. The Python VM was faster on the list pipeline. Process
timings varied substantially under load on this shared host.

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
| `total(100000)` | 1089.6 / 3.41 | 376.1 / 11.12 | 370.6 / 17.18 |
| `pipeline(100000)` | 165.0 / 3.23 | 100.4 / 15.61 | 114.6 / 23.15 |
| `calls(100000)` | 1531.7 / 3.41 | 102.9 / 11.02 | 300.6 / 17.12 |
| `fib(25)` | 172.3 / 3.54 | 93.5 / 10.99 | 157.2 / 17.15 |

The native compiler streams the ranges and can inline `increment` inside
the integer reduction. It also fuses compatible `map`, `keep` and `fold`
operations. Run the comparisons on your own hardware;
these four microbenchmarks do not predict application performance.

### Heap allocations

`.venv/bin/python -m tools.compare --allocations` runs a Go benchmark
on the compiled `pipeline(100000)` function, checking each result. It
excludes process startup, decoding and encoding. The median of three
local runs before loop fusion was 149,874 heap allocations and 4,410,308
bytes per call. After fusion it was one allocation and eight bytes.
This input stays within the checked integer path. Calls that overflow or
perform effects may allocate intermediate lists.
