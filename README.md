# ai-lang

**An experimental, statically typed programming language for AI agents.**
Read or change one function with its types, external effects and executable
examples. Ask the tools for more context when you need it.

[Try it in your browser](https://ai-lang.thirsch.de/) · [Downloads](https://github.com/thirsch/ai-lang/releases/latest) · [Language reference](SPEC.md) · [Deutsch](README.de.md)

**New in 0.7.0:** `./ai lint . --format auto` compares compact JSON, grouped
JSON and TOON for each reply. It minimizes UTF-8 bytes offline or counts
tokens with `--encoding o200k_base` and the optional tokenizer.
See [response formats](docs/ai-workflow.md#response-formats-070) and
[measurements](docs/benchmarks.md#response-costs-in-070).

Agents can [verify edits in memory](docs/ai-workflow.md), trace
dependencies, select tests and reuse bytecode. Try the
[inventory API](samples/inventory/) and the [scripted comparison](docs/benchmarks.md)
with Python, JavaScript and Go.
The [offline SDK](docs/sdk.md) includes the CLI, native VM and compiler toolchain.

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

If `venv` reports a missing `ensurepip`, install the matching `python3-venv`
package on Debian or Ubuntu. Cloning requires Git with SHA-256 support.

## Create and compile a project

From the checkout or an extracted SDK:

```sh
./ai init ../greeting
./ai test ../greeting --vm
./ai run ../greeting
./ai build ../greeting
./ai exec ../greeting/build/app.pyz
```

Both executions print `"Hello, ai-lang!"`. Edit `../greeting/main.ai`, then
repeat the test and build. You can also run the compiled archive with
`python3 ../greeting/build/app.pyz` using only the Python standard library.
The [standalone CLI](docs/compiler.md) bundles Python so `ai run` and
`ai exec` work without installing Python on the target machine.

Use `./ai check ../greeting --json` for file, line and column diagnostics
in editor or agent integrations.

### Build a native program

Use Go 1.22+ on the build machine or the [offline SDK](docs/sdk.md). Run:

```sh
./ai test samples/generics --native
./ai build samples/generics pairs::rank --native -o build/rank
./build/rank '[[{"first":"Ada","second":4},{"first":"Lin","second":8}]]'
```

Expect `["Lin","Ada"]`. The [example](samples/generics/pairs.ai) defines
`Pair[Left,Right]` and specializes it as `Score=Pair[S,I]`. The binary
includes the runtime and runs without Python, PHP or a Go installation.
See the [native compiler guide](docs/compiler.md#native-executables).

### Run a server or bytecode without Python

```sh
./ai build-vm
./build/ai-vm ../greeting/build/app.pyz
./ai build demo table::handle --native --http -o build/table
./build/table --db build/table.sqlite --port 8080
```

Visit `http://127.0.0.1:8080/table`. The SQLite build uses Go 1.26+
and pinned modules on first build, or the SDK's vendored sources.
Stop the server with Ctrl+C. See [native hosting](docs/compiler.md#native-http-and-sqlite)
for cross-compilation and database compatibility.

### Add a library or connect an editor

```sh
./ai add std:stats --project ../greeting
./ai run ../greeting stats::median '[[7,1,2,6]]'
```

Expect `{"some":"4.0"}`. See [packages](docs/packages.md) for versioned
registry dependencies, lock files and PHP export. The [VS Code extension](editors/vscode/)
provides completions, hover signatures, definitions and diagnostics while typing.
Try [generic functions and variants](samples/generics/collections.ai) with
`./ai test samples/generics --native-vm`.

## Downloads

Prefer a download? Each archive includes its own instructions.

| Download | Start here if you want to … |
|---|---|
| [Offline SDKs](https://github.com/thirsch/ai-lang/releases/latest) | Compile offline on Linux (x64 or ARM64), macOS (Intel or Apple Silicon) or Windows (x64). See the [SDK guide](docs/sdk.md). |
| [Starter ZIP](https://github.com/thirsch/ai-lang/releases/latest) | Edit Hello World and serve a small website with the interpreter. |
| [Examples ZIP](https://github.com/thirsch/ai-lang/releases/latest) | Explore orders, generics, collections, ports and SQLite. |
| [Optional PHP ZIP](https://github.com/thirsch/ai-lang/releases/latest) | Run a website on 64-bit PHP 8.1+ without installing Python. |
| [VS Code extension](https://github.com/thirsch/ai-lang/releases/latest) | Install from VSIX and [configure the CLI](editors/vscode/). |

Verify downloads against [SHA256SUMS](https://github.com/thirsch/ai-lang/releases/latest/download/SHA256SUMS).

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
| [Bytecode compiler and VM](docs/compiler.md) | `build` creates portable programs. `run --vm`, `test --vm` and `serve --vm` execute checked source on the VM. |
| [Native compiler](native_build.py) | `build --native` lowers checked expressions to Go and links a machine-code executable. `test --native` runs the inline tests through that backend. |
| [Optional transpiler](transpiler.py) | `./ai transpile examples -o app.php` emits PHP functions you can call from an existing application. |
| [Optional PHP runtime](jit/README.md) | Parses, checks and compiles changed modules on demand using PHP alone. |

The language is defined by the [grammar](ai.lark) and [specification](SPEC.md).
The **0.7.0 tools** implement the **0.3 language draft**.
The Python VM and [native VM](native/vm.go) read the same bytecode.
The native VM shares its runtime with ahead-of-time compiled programs.
See [development status](docs/roadmap.md) and [release notes](CHANGELOG.md).

## Work with the project

- [Compact model reference](CORE.txt) · [Agent workflow](docs/ai-workflow.md) · [Context and execution benchmarks](docs/benchmarks.md)
- [Language features in executable examples](tests/fixtures/features.ai) · [HTTP standard library](stdlib/server.ai)
- [Contributing and testing](CONTRIBUTING.md) · [Optional SSH deployment](docs/deployment/all-inkl.md)

Run trusted source only. The interpreter and generated code use host resources
without a sandbox. Keep development servers on loopback.

Code: [MIT](LICENSE). The site includes [Manrope](website/manrope-license.txt)
and [JetBrains Mono](website/jetbrains-license.txt) under the SIL Open Font License.
