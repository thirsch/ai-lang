# ai-lang examples

Use Python 3.10+ from the extracted directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python ai.py test .
.venv/bin/python ai.py run hello hello::greet '["Ada"]'
.venv/bin/python ai.py run website numbers::sum '[[12,18,12]]'
.venv/bin/python ai.py ctx examples store::quote
.venv/bin/python ai.py impact examples store::quote
.venv/bin/python ai.py test examples --affected store::quote --json
.venv/bin/python ai.py test samples/inventory --vm
```

On Windows use `py -m venv .venv` and `.venv\Scripts\python.exe`.
The nested array above passes one list to `sum`. Expect `42`.
`examples/` connects a billing calculation, a storage port and a view.
`tests/fixtures/features.ai` demonstrates collections, decimals and typed JSON.
`samples/generics/` demonstrates generic functions, records and variants.
With Go 1.22+ available, try `.venv/bin/python ai.py test . --native-vm`
and `.venv/bin/python ai.py test . --native`.
The `.php` templates are only used by the optional transpiler.

For a local SQLite demo, run
`.venv/bin/python ai.py serve demo table::handle --db table.sqlite --port 8080`
and visit http://127.0.0.1:8080/table. Keep this unauthenticated demo local.

[Documentation](https://github.com/thirsch/ai-lang) · MIT (see `LICENSE`)
