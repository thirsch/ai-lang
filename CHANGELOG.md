# Changelog

## 0.7.0 — 2026-12-29

- Add TOON 4.4 output and per-reply `--format auto` to `ctx`, `impact`,
  `lint`, `test` and `agent`. Preserve CLI defaults and JSON Lines requests.
- Compare complete messages in UTF-8 bytes or optional `o200k_base` tokens.
  Include a Python reader and a reproducible [benchmark](docs/benchmarks.md#response-costs-in-070).
- Bundle `std:toon` for text and integer arrays. Language draft 0.3 and
  bytecode format 1 stay unchanged.

## 0.6.0 — 2026-12-29

- Check an edit before writing. `ai edit` accepts a body or one token
  replacement and optional inline tests. `ai agent` serves the same
  checks over JSON lines and reuses typed bodies and bytecode in memory.
- Add `ai impact`, `ai explain`, `ai snapshot`, `ai lint`, `ai fix`,
  budgeted `ai ctx`, structured test failures and `ai test --affected`
  or `--since`. LSP clients can request `ai.impact` and `ai.explain`.
- Add six packages: CSV records, typed JSON, time, validation, and
  replayable file and HTTP operations. Add a versioned SQLite inventory API.
- Verify identical scripted order changes in four languages. Keep the
  0.3 language draft and bytecode format 1.

## 0.5.0 — 2026-12-29

- Start a stdio language server with `ai lsp`. Request signatures, definitions,
  completions, diagnostics and focused function context for unsaved edits.
- Inspect execution with `ai debug`, function and line breakpoints, source
  stepping, local variables, call stacks and ordered port replay.
- Add `std:lists`, `std:math` and `std:dates`. Ship a tested read-only registry
  with the website, accessible through `--registry public`.
- Speed up simple mapped integer sums in the Python VM. Budgeted runs still
  execute the original instructions. Language draft 0.3 and bytecode format 1
  are unchanged.
- Compare a batch of order reports with Python and JavaScript. Keep temporary
  SDK sources out of concurrent project scans.

## 0.4.0 — 2026-12-29

The tools implement language draft 0.3. The language and bytecode format
remain experimental. Rebuild bytecode from source when upgrading the tools.

- Compile native executables and inline tests through Go, with tail calls,
  checked integer arithmetic and fused collection loops. Measure latency,
  throughput, peak memory and allocations with `python -m tools.compare`.
- Build native HTTP servers with versioned SQLite storage. Cross-compile
  for Linux, Windows and macOS with `--target`.
- Introduce language draft 0.3 with inferred generic functions and named
  record and variant specializations across all backends.
- Resolve local packages and exact versions from static registries, verify
  dependency locks and export sources for PHP. Include `std:stats` and `std:text`.
- Provide a VS Code extension with incremental diagnostics, symbol completion,
  hover signatures and definitions.
- Create a project with `ai init`. Compile a function with `ai build` and
  run it with `ai exec` or Python's standard library.
- Use `--vm` for source execution, tests and HTTP handlers. The stack VM
  supports tail calls, explicit frames, bounded instruction counts, optimized
  loops and ordered port replay.
- Inspect source diagnostics with line and column information, including
  machine-readable `ai check --json` output.
- Build and smoke-test a standalone CLI with an embedded Python runtime.
- Run bytecode independently of Python with `ai build-vm` and `ai test --native-vm`.
  Package the CLI, native VM, Go toolchain and SQLite sources as an offline SDK.

## 0.3.0 — Experimental · 2026-12-28

First public release. The language and the standard library may change.

- Run typed `.ai` functions, inline tests and local web apps with the Python
  reference interpreter. Extract a function and its dependencies with `ctx`.
- Serve HTML and JSON from typed handlers. Try the project website, a
  minimal starter or a versioned SQLite card table.
- Optionally export PHP or use the self-contained incremental PHP runtime.
  Module changes invalidate affected dependents; failed web builds can fall
  back to the last successful generation.
- Download the starter, examples or PHP package and verify `SHA256SUMS`.

The syntax follows language draft 0.2. The runtime has no sandbox or execution
budget. Only run code you trust.
