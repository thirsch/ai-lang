# ai-lang

**An experimental, statically typed programming language for AI agents.**
Read or change one function with its types, external effects and executable
examples. Ask the tools for more context when you need it.

[Try it in your browser](https://ai-lang.thirsch.de/) · [Downloads](https://github.com/thirsch/ai-lang/releases/tag/v0.3.0) · [Language reference](SPEC.md) · [Deutsch](README.de.md)

```ai
@hello;

greet(name:S):S="Hello, "++name++"!";
#greet("World")="Hello, World!";
```

`@hello` names a module. `greet` takes and returns a string (`S`).
The `#` line is a test. Change either string and the test checks your edit.

## Run your first program

The reference interpreter runs `.ai` source directly. You need Python 3.10+
and `venv`. **PHP is optional.** Running a program does not call an AI service
or require an API key.

```sh
git clone https://github.com/thirsch/ai-lang.git
cd ai-lang
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./ai test hello
./ai run hello hello::greet '["World"]'
```

Expected result: `"Hello, World!"`. Edit [hello/hello.ai](hello/hello.ai)
and run the test again. On Windows, use `py -m venv .venv`, install with
`.venv\Scripts\python.exe -m pip install -r requirements.txt` and replace
`./ai` with `.venv\Scripts\python.exe ai.py`.

Prefer a download? Each archive includes its own instructions.

| Download | Start here if you want to … |
|---|---|
| [Starter ZIP](https://github.com/thirsch/ai-lang/releases/download/v0.3.0/ai-lang-0.3.0-starter.zip) | Edit Hello World and serve a small website with the interpreter. |
| [Examples ZIP](https://github.com/thirsch/ai-lang/releases/download/v0.3.0/ai-lang-0.3.0-examples.zip) | Explore tested functions, modules, collections, ports and SQLite. |
| [Optional PHP ZIP](https://github.com/thirsch/ai-lang/releases/download/v0.3.0/ai-lang-0.3.0-php.zip) | Run a website on 64-bit PHP 8.1+ without installing Python. |

## Try a real example

```sh
./ai check examples
./ai test examples
./ai run examples bill::total '[[{"qty":2,"cents":70}]]'
./ai ctx examples store::quote
```

`bill::total` returns `{"ok":140}`. The outer array contains the function
arguments; the inner array is one list of invoice lines.

`ctx` prints the implementation and tests for `store::quote` together with
the declarations it needs. In that view, `bill::total` has a signature
but no body. To inspect its calculation, add `bill::total` to the command.

```ai
@store;
$load(id:S):[bill::Line]!bill::Fault;
quote(id:S):I!bill::Fault~load=bill::total(load(id)?);
#quote("b")=err(bill::Missing("b"))~[load("b")=err(bill::Missing("b"))];
```

`$load` is an operation supplied by the host. `~load` declares its effect,
`?` propagates a failure, and the test specifies the exact call and response.
No database is contacted during that test.

## Make a website

```sh
./ai serve starter/src home::handle --port 8080
```

Visit [localhost:8080](http://127.0.0.1:8080/). [Edit the starter](docs/first-website.md)
or stop the server with Ctrl+C and run `.venv/bin/python -m tools.preview`
to serve [this project's own site](website/) with the interpreter.
The [card table](demo/table.ai) is a separate local SQLite example.

## Execution options

| Implementation | What it does |
|---|---|
| [Reference interpreter](interpreter.py) | Checks and evaluates `.ai` programs in Python. `run`, `test` and `serve` use this path. |
| [Optional transpiler](transpiler.py) | `./ai transpile examples -o app.php` emits PHP functions you can call from an existing application. |
| [Optional PHP runtime](jit/README.md) | Parses, checks and compiles changed modules on demand using PHP alone. |

The language is defined by the [grammar](ai.lark) and [specification](SPEC.md).
The **0.3.0 tool release** implements the **0.2 language draft**.
There is no standalone native executable or bytecode VM yet.
See [implementation ideas](docs/roadmap.md) and [release notes](CHANGELOG.md).

## Work with the project

- [Compact model reference](CORE.txt) · [Agent workflow](docs/ai-workflow.md) · [Context measurements](docs/benchmarks.md)
- [Language features in executable examples](tests/fixtures/features.ai) · [HTTP standard library](stdlib/server.ai)
- [Contributing and testing](CONTRIBUTING.md) · [Optional SSH deployment](docs/deployment/all-inkl.md)

Run trusted source only. The interpreter and generated code use host resources
without a sandbox. Keep development servers on loopback.

Code: [MIT](LICENSE). The site includes [Manrope](website/manrope-license.txt)
and [JetBrains Mono](website/jetbrains-license.txt) under the SIL Open Font License.
