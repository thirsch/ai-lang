# Working on ai-lang

- Use English for code, documentation, tests and default UI strings. Keep
  German translations in `*.de.md` or behind the website's `/de` route.
- Start with `CORE.txt` and `./ai ctx <source> module::function`. Request
  more bodies only when behavior matters. Edit `.ai` files, not context stubs.
- Keep signatures, exact effect sets and `#` examples together. Add a test
  for the changed behavior. Replay every external call in order.
- `SPEC.md` and `ai.lark` define the language. Keep implementations consistent;
  PHP is optional. Do not introduce PHP dependencies into the interpreter.
- Run `./ai check .`, `./ai test .` and `.venv/bin/python -m unittest discover
  -s tests -v`. For runtime changes run the PHP tests where available.
- Do not commit generated code, ZIPs, database files, local deployment notes
  or credentials. Publishing and deployment are separate from testing.
