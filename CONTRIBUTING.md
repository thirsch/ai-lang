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

The interpreter works without PHP. Optional integration tests detect `php`
on `PATH` or in `.venv/bin/`. Use 64-bit PHP 8.5 with both `sqlite3` and
`pdo_sqlite` for the full suite. The hosting deployer additionally requires
`zip`. Do not deploy from pull requests.

When changing language behavior, check `SPEC.md`, `CORE.txt`, the grammar,
type and effect checks, the reference interpreter, compiler, VM and optional PHP targets.
Keep executable examples and the German translation consistent. Report
security issues privately to the maintainer; never post credentials in issues.
