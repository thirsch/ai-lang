# ai-lang offline SDK

Extract the entire archive with a tool that preserves executable bits.
Keep `ai`, `go/` and `vendor/` together. The CLI includes CPython and Lark.
It uses the adjacent Go toolchain and pinned SQLite sources when compiling
native programs. The build host needs a compatible OS, architecture, system
libraries, a writable temporary directory and space for the Go build cache.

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

This development SDK is for local evaluation. See `LICENSE`, `licenses/`,
`go/LICENSE`, `go/PATENTS` and the individual licenses in `vendor/`. Review
platform library licenses and redistribution requirements before publication.
