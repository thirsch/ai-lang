# Compiler and virtual machine

Available since 0.4.0. The grammar and type system are
shared with the reference interpreter. PHP is optional throughout.

## Build a single program

After [setup](../README.md#run-your-first-program):

```sh
./ai build examples bill::total -o build/bill.pyz
./ai exec build/bill.pyz '[[{"qty":2,"cents":70}]]'
python3 -I -S build/bill.pyz '[[{"qty":2,"cents":70}]]'
```

Both commands print `{"ok":140}`. The first uses the CLI's VM. The second
uses the archive's embedded VM on Python 3.10+ with `site` disabled. You
can copy the archive to another machine without the project or Lark.
On Unix the executable bit and shebang also allow `./build/bill.pyz`.

`ai init` creates `main.ai` and [a package manifest](packages.md) in a new
or empty directory. From a project directory, `ai check`, `ai test`,
`ai run` and `ai build` default to `.`.
`run` and `build` select `main::main` when no entry point is supplied. This
is a CLI convention. Entry points need concrete signatures. Use a typed
wrapper to select an instance of a generic function.
`ai build` writes `build/app.pyz` by default, using an atomic replacement.
It checks the entire project. Run `ai test` separately to execute examples.

## Native bytecode VM

```sh
./ai build-vm
./build/ai-vm build/bill.pyz '[[{"qty":2,"cents":70}]]' --limit 500
./ai test . --native-vm
```

The [independent VM](../native/vm.go) reads `program.json` directly from
the archive. It runs format 1 bytecode with explicit call frames, streamed
ranges, tail calls, ordered port replay and optional instruction budgets.
The executable needs no Python installation. Run only trusted archives.
Build it with the same Go toolchain and `--target` options as a native CLI.

## Native executables

With Go 1.22+ on `PATH`, or at `.venv/bin/go` in a checkout:

```sh
./ai test examples --native
./ai build examples store::quote --native -o build/quote
./build/quote '["a"]' --replay '[["store::load",["a"],{"ok":[{"qty":2,"cents":70}]}]]'
```

The result is `{"ok":140}`. Without `-o`, the default is `build/app`
under the source directory (`build/app.exe` on Windows). Existing source
files and unrelated binaries are protected. A successful build replaces
the previous ai-lang executable atomically. Use a separate output per target.

The [backend](../native_build.py) emits Go functions and control flow from
the checked expression tree, then invokes the local Go compiler with cgo
disabled. CLI programs use only the Go standard library.
The [native runtime](../native/runtime.go) provides support
for typed JSON, immutable collections, replay and arithmetic. Machine integers
promote to arbitrary precision on overflow. Decimal operations use integer
millionths. The output is a program for one OS and architecture. The compiler
frontend uses Python. The [offline SDK](sdk.md) supplies both toolchains.

`--target` accepts `linux/amd64`, `linux/arm64`, `windows/amd64`,
`darwin/amd64` and `darwin/arm64`. For example:

```sh
./ai build hello hello::greet --native --target windows/amd64 -o build/greet.exe
./ai build-vm --target linux/arm64 -o build/ai-vm-arm64
```

Local validation covered Linux x86-64 directly and Linux ARM64 via QEMU.
The [platform workflow](../.github/workflows/ci.yml) builds and executes
programs, the VM and the offline SDK on each of the five target platforms.

For pure integer arithmetic in `map`, `keep` and `fold`, the compiler can
generate a loop with checked 64-bit operations and inline one level of
arithmetic calls. If an input or intermediate result exceeds that range,
the runtime repeats the pure loop with arbitrary precision. The input and
initial accumulator are evaluated only once, including any external calls.
Loops with effects or early returns use the general implementation directly.
For pure integer pipelines, a `fold` can consume a chain of `map` and `keep`
in one pass over a range or input list. The optimization also handles a
single local binding. See [allocation measurements](benchmarks.md#heap-allocations).

`test --native` builds a separate temporary executable with all inline
examples and their ordered traces. Ordinary application binaries include
the entry point and reachable functions. Use trusted code. Tail calls,
including mutual recursion, run in a loop. Other calls use the Go stack.
Native machine code has no VM instruction limit. CLI ports require `--replay`.

## Native HTTP and SQLite

```sh
./ai build demo table::handle --native --http -o build/table
./build/table --port 8080 --db build/table.sqlite
```

Alternatively `./ai serve demo table::handle --native --port 8080 --db build/table.sqlite`
builds and starts a temporary server. Visit `http://127.0.0.1:8080/table`.
The development host binds only to loopback. `--port 0` selects a free port.
It limits bodies to 1 MiB, checks UTF-8, removes the query string, lowercases
header names and supports both JSON and HTML responses. `server::now` returns
Unix milliseconds. `server::random` uses the operating system random source.
The host serves the compiled handler; external static assets need a separate server.

Handlers declaring `server::load` or `server::save` require `--db FILE`.
The SQLite adapter shares `ai_entries` and version-checked writes with
the Python and PHP hosts. Only this build mode needs Go 1.26+ and the
modules pinned in `native/go.mod` and `native/go.sum`. It downloads missing
modules through the Go proxy. To prepare a source checkout for offline builds,
run `go mod download` in `native/` first and set `GOPROXY=off` when building.
The SDK already includes the sources. The resulting server needs no external
database executable, SQLite library or interpreter.

## Work with external calls

```sh
./ai build examples store::quote -o build/quote.pyz
./ai exec build/quote.pyz '["a"]' --replay '[["store::load",["a"],{"ok":[{"qty":2,"cents":70}]}]]'
./ai run examples store::quote '["a"]' --vm --replay '[["store::load",["a"],{"ok":[{"qty":2,"cents":70}]}]]'
```

Ports use the same typed boundary and strict call order as interpreted
programs. A missing, extra or mismatched replay step fails. To supply the
standard HTTP ports instead, start a development server:

```sh
./ai serve starter/src home::handle --vm --port 8080
```

Restart after changes. Run `.venv/bin/python -m tools.preview --vm` to try
the whole project website, including static assets.

## Build the standalone CLI

On the target platform, with the project environment set up:

```sh
.venv/bin/python -m pip install pyinstaller==6.22.3
.venv/bin/python -m tools.standalone
dist/standalone/ai --version
dist/standalone/ai exec build/bill.pyz '[[{"qty":2,"cents":70}]]'
```

PyInstaller bundles CPython, Lark, the compiler, VM, standard library and
optional PHP templates in one platform-specific executable. The build
requires a shared Python library and platform tools such as `objdump` on
Linux. The smoke test runs the binary outside the checkout with a restricted
`PATH`. For `--native`, `--native-vm` and `build-vm`, the standalone CLI
needs Go on `PATH` or the adjacent SDK toolchain. Build on a compatible OS
and CPU. Linux binaries depend on the host
libc. The Windows CLI needs the Microsoft Visual C++ v14 x64 runtime.
The binary is for local evaluation; check third-party license and
distribution requirements before redistributing it.

To package the CLI, native VM, Go toolchain and SQLite dependencies, run
`.venv/bin/python -m tools.sdk` after `tools.standalone` with Python 3.14
and Go 1.26+. It tests compilation, bytecode and SQLite with an empty `PATH`,
an empty module cache and downloads disabled, then writes a ZIP and SHA-256
checksum in `dist/`. See [SDK instructions](sdk.md).

## Execution and limits

The [compiler](../ai_compiler.py) lowers checked expressions to stack
instructions, assigns local slots and patches branch targets. It starts at the
entry point, includes reachable functions and ports and retains the project's
type metadata. It can inline single operations that consume each argument
once in order. A `range` consumed directly by a loop is streamed. Simple
binary loops can use specialized operations. Other loops execute a body
per element, preserving call order, stable sorting and `?` propagation.

The [VM](../vm.py) uses explicit frames. A call in tail position replaces
its caller's frame, including across mutually recursive functions. A failed
`?` exits just the current function. The `.pyz` contains an internal,
versioned JSON instruction stream, runtime modules and license. Never store
secrets in source literals. Compiled programs remain inspectable.

`--limit N` on `run`, `test`, `exec` and the archive launcher sets a positive
instruction budget per invocation and selects the VM. Materialized ranges
and specialized loops additionally charge one unit per element. Counts can
change with compiler optimizations. This does **not** bound memory, elapsed
time, host calls or individual built-ins. Only execute trusted programs.

## Diagnostics

`ai check --editor` reads a JSON object mapping existing project file paths
to unsaved text from standard input. It checks the combined snapshot without
writing files. Successful reports include the same `symbols` array as
`ai symbols .`. For a persistent session, `ai check --editor-stream`
accepts one complete JSON object per line and writes one report per line.
It reuses parsed modules and checked bodies from the last successful
snapshot. A signature or type declaration change invalidates all checked
bodies. The `reused` count reports how many bodies were retained. Examples,
name resolution and transitive effects are checked on each request.

`ai check --json` writes one object to standard output. Success exits 0
with `ok: true`, a module count and an empty `diagnostics` array. Invalid
source exits 1 with `ok: false` and the first diagnostic. Source positions
are one-based; columns count Unicode code points. File errors may lack a
source position. The terminal format includes the source line and a caret.

```json
{"ok":false,"diagnostics":[{"kind":"type","file":"main.ai","line":2,"column":7,"message":"incompatible types B and I","symbol":"main::f"}]}
```
