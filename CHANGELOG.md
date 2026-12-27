# Changelog

## 0.4.0 — Unreleased

- Compile native executables and inline tests through Go, with checked
  integer loops. Compare latency, throughput and peak memory with Python
  and PHP using `python -m tools.compare` and `--batch 32`.
- Introduce language draft 0.3 with generic record templates and named
  specializations across all backends.
- Resolve local packages, verify dependency locks and export sources for
  PHP. Include `std:stats` and `std:text`.
- Provide a VS Code extension with diagnostics and symbol completion.
- Create a project with `ai init`. Compile a function with `ai build` and
  run it with `ai exec` or Python's standard library.
- Use `--vm` for source execution, tests and HTTP handlers. The stack VM
  supports tail calls, explicit frames, bounded instruction counts, optimized
  loops and ordered port replay.
- Inspect source diagnostics with line and column information, including
  machine-readable `ai check --json` output.
- Build and smoke-test a standalone CLI with an embedded Python runtime.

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
