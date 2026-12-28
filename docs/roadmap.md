# Development status: 0.4.0-dev

The reference interpreter walks a checked syntax tree in Python.
The [development compiler](compiler.md) targets two stack VMs with explicit
call frames, tail calls and instruction budgets. The native VM reads the same
`.pyz` archive as the Python VM. The [native backend](compiler.md#native-executables)
uses Go to produce application binaries with an optional loopback HTTP host
and SQLite storage. The standalone CLI bundles CPython. Both PHP paths remain
optional, including the incremental compiler for shared hosting.

## Available for local testing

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

Before distributing SDKs, check the results for the exact release commit,
review third-party notices and verify the release checksums. The current
public release is 0.3.0; these changes are in the development checkout.
