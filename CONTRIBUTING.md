# Contributing

Use the [quickstart](README.md#run-your-first-program) and a topic branch.
Include a small `.ai` reproducer, expected behavior and a regression test.
Write public documentation and error messages in English.

```sh
./ai check .
./ai test .
./ai test . --vm
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m tools.downloads
```

With Go 1.22+ available, also run `./ai test . --native` and
`./ai test . --native-vm`. To include SQLite integration tests use Go
1.26+ and run `go mod download` in `native/` before running the suite.
For the VS Code
extension use Node 24, `PYTHON=.venv/bin/python node --test tests/editor.test.js`
and `.venv/bin/python -m tools.vsix` with `@vscode/vsce` 4.1.1 on `PATH`.
The VSIX is written under `dist/`. No marketplace upload is performed.

The interpreter works without PHP. Optional integration tests detect `php`
on `PATH` or in `.venv/bin/`. Use 64-bit PHP 8.5 with both `sqlite3` and
`pdo_sqlite` for the full suite. The hosting deployer additionally requires
`zip`. Do not deploy from pull requests.

When changing language behavior, check `SPEC.md`, `CORE.txt`, the grammar,
type and effect checks, the reference interpreter, compiler, VM and optional PHP targets.
Keep executable examples and the German translation consistent. Report
security issues privately to the maintainer; never post credentials in issues.
