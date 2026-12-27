# Compiler and virtual machine

Available in the 0.4 development checkout. The grammar and type system are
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
or empty directory. From a project
directory, `ai check`, `ai test`, `ai run` and `ai build` default to `.`.
`run` and `build` select `main::main` when no entry point is supplied. This
is a CLI convention. The language permits any named function as an entry.
`ai build` writes `build/app.pyz` by default, using an atomic replacement.
It checks the entire project. Run `ai test` separately to execute examples.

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
and module downloads disabled. It includes the [native runtime](../native/runtime.go)
for typed JSON, immutable collections, replay and arithmetic. Machine integers
promote to arbitrary precision on overflow. Decimal operations use integer
millionths. The output is a program for one OS and architecture. Only Linux
x86-64 has been exercised here. The compiler frontend still uses Python.

For pure integer arithmetic in `map`, `keep` and `fold`, the compiler can
generate a loop with checked 64-bit operations and inline one level of
arithmetic calls. If an input or intermediate result exceeds that range,
the runtime repeats the pure loop with arbitrary precision. The input and
initial accumulator are evaluated only once, including any external calls.
Loops with effects or early returns use the general implementation directly.

`test --native` builds a separate temporary executable with all inline
examples and their ordered traces. Ordinary application binaries include
the entry point and reachable functions. Use trusted code. Native execution
uses the Go call stack and has no VM instruction limit. CLI ports require
`--replay`; compiling an HTTP handler produces a function that accepts JSON
requests, not a listening server. Use `serve` for local HTTP.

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
`PATH`. Build on a compatible OS and CPU. Linux binaries depend on the host
libc. The binary is for local evaluation; check third-party license and
distribution requirements before redistributing it.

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

`ai check --json` writes one object to standard output. Success exits 0
with `ok: true`, a module count and an empty `diagnostics` array. Invalid
source exits 1 with `ok: false` and the first diagnostic. Source positions
are one-based; columns count Unicode code points. File errors may lack a
source position. The terminal format includes the source line and a caret.

```json
{"ok":false,"diagnostics":[{"kind":"type","file":"main.ai","line":2,"column":7,"message":"incompatible types B and I","symbol":"main::f"}]}
```
