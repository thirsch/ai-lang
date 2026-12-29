# Release scope: 0.5.0

The goal is to edit, diagnose and distribute a real project with the same
tools an agent can drive. Keep language draft 0.3 and bytecode format 1.

| Area | Acceptance check |
|---|---|
| Editor interoperability | An LSP client can check unsaved edits, complete qualified names, follow definitions, inspect signatures and request focused context over stdio. |
| Debugging | Stop at a function or source line, inspect locals and callers, step into or over calls, then finish a run with ordered replay. |
| Standard library | Add `std:lists`, `std:math` and `std:dates` through the same dependency manager as `std:stats` and `std:text`. |
| Distribution | Search a curated HTTPS catalog, pin a package, restore a reviewed lock and build offline. Publishing remains local staging followed by review. |
| Python VM | Accelerate simple mapped sums without changing bytecode, instruction budgets or effect order. Compare against the same code without the optimization. |
| Real project | Check an order report against independent Python and JavaScript implementations on the same JSON inputs, including invalid data. |

The reference interpreter walks a checked syntax tree in Python.
The [compiler](compiler.md) targets two stack VMs with explicit
call frames, tail calls and instruction budgets. The native VM reads the same
`.pyz` archive as the Python VM. The [native backend](compiler.md#native-executables)
uses Go to produce application binaries with an optional loopback HTTP host
and SQLite storage. The standalone CLI bundles CPython. Both PHP paths remain
optional, including the incremental compiler for shared hosting.

## Baseline from 0.4.0

- [Generic functions, records and variants](../samples/generics/) with
  inferred call types and named specializations.
- [Static registries](packages.md) with local staging, exact versions,
  checksum verification and offline builds.
- [Incremental VS Code diagnostics](../editors/vscode/) for unsaved edits.
- [Offline SDK](sdk.md) with a native VM, compiler and vendored dependencies.
- [Benchmarks](benchmarks.md) for process latency, throughput, memory
  and integer pipeline allocations.

## Platform checks and release status

The [CI workflow](../.github/workflows/ci.yml) runs on Linux x86-64 and
ARM64, Windows x86-64, and macOS on Intel and Apple Silicon. Each target
runs the language tests on all four execution paths, exercises the package
manager and HTTP/SQLite host, and builds and tests a relocated offline SDK.
The benchmark jobs check the computed results. Their timings depend on
runner load and have no pass/fail threshold.

See the [release downloads](https://github.com/thirsch/ai-lang/releases/tag/v0.5.0)
for platform archives and SHA-256 checksums. The language and bytecode
format are experimental. Keep source files so you can rebuild with future releases.
