# Changelog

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
