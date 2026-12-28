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

## Before a public release

Linux x86-64 was tested locally. Linux ARM64 application and VM binaries
were exercised under QEMU. Windows x86-64 and macOS x86-64/ARM64 builds
were cross-compiled. Confirm execution on target hardware and check the
platform CI results. Review third-party notices, platform compatibility
and release checksums before distributing SDKs. The current public
release is 0.3.0; these changes are in the development checkout.
