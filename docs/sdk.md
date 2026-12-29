# ai-lang offline SDK

Choose the ZIP matching your **build machine** from the
[latest release](https://github.com/thirsch/ai-lang/releases/latest).
`darwin` means macOS, `arm64` includes Apple Silicon, and `amd64` means
64-bit Intel or AMD. Linux builds target glibc. Check the ZIP against
`SHA256SUMS` with `sha256sum`, `shasum -a 256` or PowerShell `Get-FileHash`.
The binaries are unsigned and the macOS packages are not notarized.

On Windows, install the [Microsoft Visual C++ v14 x64 runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist)
if missing before going offline. The CLI uses the system runtime.
See `licenses/Python.txt` for terms covering the Microsoft code linked
into the Windows Python distribution.

Extract the entire archive with a tool that preserves executable bits.
Keep `ai`, `go/` and `vendor/` together. The CLI includes CPython and Lark.
It uses the adjacent Go toolchain and pinned SQLite sources when compiling
native programs. The build host needs a compatible OS, architecture, system
libraries, a writable temporary directory and space for the Go build cache.
Run the examples from the extracted directory. In PowerShell, use `.\ai.exe`
and `.\ai-vm.exe`, and add `.exe` to native output names and invocations.

```sh
./ai init hello
./ai build hello
./ai-vm hello/build/app.pyz
./ai add std:stats --project hello
./ai build hello stats::median --native -o median
./median '[[3,7,5]]'
```

Expect `"Hello, ai-lang!"` from the bytecode VM and `{"some":"5.0"}` from
the native executable. Use `--target linux/arm64`, `linux/amd64`,
`darwin/arm64`, `darwin/amd64` or `windows/amd64` for cross-compilation.
Give Windows executables an `.exe` suffix. Try the included SQLite example:

```sh
./ai build demo table::handle --native --http -o table
./table --port 8080 --db state.sqlite
```

Visit `http://127.0.0.1:8080/table`. The host listens on loopback.
Stop it with Ctrl+C.

Run `./ai debug hello` and enter `locals`, then `continue`. Use `./ai lsp`
as a stdio language server in your editor. The 0.7.0 SDK includes twelve
libraries for offline use. `./ai agent hello` reads one JSON request per
line. Try `{"op":"ctx","targets":["main::main"],"budget":256}`.
Use `./ai test hello --format toon` for TOON or `--format auto` to minimize
UTF-8 bytes. The SDK runs offline; exact token counting requires the source CLI.
See the [tooling guide](https://github.com/thirsch/ai-lang/blob/main/docs/tooling.md).

Use trusted projects only. The compiler and runtime have no sandbox.
See `LICENSE`, `licenses/README.md`, `licenses/components.txt`, `go/LICENSE`,
`go/PATENTS` and the individual licenses in `vendor/` for redistribution.
