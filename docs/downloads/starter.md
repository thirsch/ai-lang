# ai-lang starter

Unzip, open a terminal in the extracted folder and install the interpreter's
one dependency. You need Python 3.10+ and `venv`. No PHP or API key is needed.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python ai.py run hello hello::greet '["World"]'
.venv/bin/python ai.py test src
.venv/bin/python ai.py serve src home::handle --port 8080
```

Open http://127.0.0.1:8080/ and look for **Hello, ai-lang!**. Stop the
development server with Ctrl+C. Change `title()` and its `#title()` test in
`src/home.ai`, rerun the test and restart the server. Try
`.venv/bin/python ai.py ctx src home::handle` for a focused context.

On Windows use `py -m venv .venv` and `.venv\Scripts\python.exe`.
On macOS/Linux, `./ai` is shorthand for `.venv/bin/python ai.py`
(`chmod +x ai` if your ZIP tool dropped the executable bit).
The included `.php` files are templates for optional PHP export.

To try the bytecode compiler, run
`.venv/bin/python ai.py build hello hello::greet -o build/greet.pyz` and
`.venv/bin/python build/greet.pyz '["World"]'`. With Go 1.22+ installed,
`.venv/bin/python ai.py build-vm` builds a separate runner for the same archive.

[Documentation](https://github.com/thirsch/ai-lang) · MIT (see `LICENSE`)
