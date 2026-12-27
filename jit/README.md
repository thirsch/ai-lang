# Optional PHP runtime

[Deutsch](README.de.md) · [Project documentation](https://github.com/thirsch/ai-lang)

This implementation parses `.ai` files, checks types and effects, emits PHP
and reuses compiled modules on the server. It runs on 64-bit PHP 8.1+.
Use a supported PHP release for public hosting. No Python, Composer or
background service is required on the server.

## CLI from a source checkout

```sh
php jit/cli.php build examples build/cache
php jit/cli.php build examples build/cache
php jit/cli.php test examples build/cache
php jit/cli.php run examples build/cache bill::total '[[{"qty":2,"cents":70}]]'
```

The second build should report `"rebuilt": []`. The final command prints
`{"ok":140}`. For the ready-to-run PHP ZIP, see the README in its root.

## Local card table demo

The separate card table package is built with `python3 -m tools.pack_jit`
from a checkout. Extract `build/ai-lang-all-inkl.zip` into an empty directory.
From there, with PDO SQLite or SQLite3:

```sh
php -S 127.0.0.1:8080 -t public public/index.php
```

```sh
curl http://127.0.0.1:8080/table
curl -H 'Content-Type: application/json' -d '{"version":0,"card":"HA"}' \
  http://127.0.0.1:8080/play
```

The first request creates `var/table.sqlite` and `var/cache/`. Repeating
the move returns HTTP 409. This demo lacks authentication and player
authorization. Keep it local or behind access control.

## Hosting and updates

Set the document root to **`public/` only**. Never provide public access to
`src/`, `ai-lang/` or `var/`. Apache needs `mod_rewrite` and `.htaccess`
support. Allow PHP to read the application and write to `var/` only.
Use one cache per application. Cached PHP is executable code. Allow only
trusted developers to upload sources.

`public/index.php` selects a handler taking a `server::Request` and returning
`server::Response` or `server::WebResponse`. The demo uses `table::handle`.
Only `server::load`, `server::save`, `server::now` and `server::random` are
available as HTTP ports. A plain website needs no database.

For manual updates, upload a single module under a temporary extension and
rename it to `.ai` once complete. For several changes create `src/.uploading`
first and remove it after all files have been updated. The web stub keeps the
last working generation while that marker exists. Upgrade the compiler and
runtime together, following the host's OPcache refresh guidance.

## Cache and failure behavior

- Each request hashes source contents, PHP version, compiler, runtime and
  standard library. A hit skips loading compiler classes.
- A body-only edit rebuilds its module. Public interface changes invalidate
  transitive consumers. Effects are checked across the call graph.
- `flock` serializes writers. Immutable files and atomic replacement of
  `var/cache/current.json` keep a request on one generation.
- The web entry point logs compilation errors and can keep serving a previous
  generation of the same handler. Without one it returns HTTP 503. Handler
  failures return 500. Requests are never automatically replayed.
- Builds check inline test types. Execute the tests explicitly with `test`.
  The CLI reports invalid sources even when the web stub has a fallback.
- Clear only `var/cache/` during maintenance with no requests in flight.
  This removes the fallback until a successful rebuild. Preserve SQLite data.

For the demo, use a separate validation cache:

```sh
php ai-lang/jit/cli.php build src var/check table::handle
php ai-lang/jit/cli.php test src var/check
```

## Export from Python instead

`./ai transpile examples -o app.php` generates a library of namespaced PHP
functions. Pass well-formed values and supply any declared ports as trailing
callables in qualified-name order. Use `--cli` for a JSON CLI with runtime
argument checks. `--native-int` is an opt-in optimization: use it only if
all inputs, intermediates and outputs fit signed 64-bit integers.
