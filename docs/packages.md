# Packages and registries

`ai init` creates `main.ai` and `ai.json`. A package has a name, a three-part
version and a map of dependencies. Use the project directory as the source
argument so the CLI can find the manifest. For example, from a checkout:

```sh
./ai init ../report
./ai add std:stats --project ../report
./ai add std:text --project ../report
./ai run ../report stats::median '[[7,1,2,6]]'
./ai run ../report text::repeat '["ab",3]'
./ai test ../report --vm
```

The outputs are `{"some":"4.0"}` and `"ababab"`. Browse the tested
[statistics](../stdlib/packages/stats/stats.ai) and [text](../stdlib/packages/text/text.ai)
modules. Their sources ship with the CLI.

The SDK also includes:

| Add with `ai add` | Functions |
|---|---|
| [`std:lists`](../stdlib/packages/lists/lists.ai) | Generic `first`, `last`, `take`, `drop`, `flatten` and `unique` (first occurrence wins). |
| [`std:math`](../stdlib/packages/math/math.ai) | Integer `abs`, `gcd`, `lcm`, `clamp` and `power`. Invalid bounds or negative exponents return `none`. |
| [`std:dates`](../stdlib/packages/dates/dates.ai) | Gregorian `Date{year,month,day}`, `leap`, `days`, `valid` and `next`. Dates start at year 1. No clock or time zone access. |
| [`std:csv`](../stdlib/packages/csv/csv.ai) | `encode` and `decode` one comma-separated record. Quoted cells may contain line breaks. The empty record represents one empty field. |
| [`std:json`](../stdlib/packages/json/json.ai) | Parse string or integer dictionaries, get a string field, encode and decode lines of string dictionaries. |
| [`std:toon`](../stdlib/packages/toon/toon.ai) | Read and write canonical TOON 4.4 root arrays: `encode` / `decode` for `[S]`, `encodeInts` / `decodeInts` for `[I]`. |
| [`std:time`](../stdlib/packages/time/time.ai) | UTC clock fields from Unix seconds, seconds since midnight and expiry checks. `server::now()` supplies milliseconds. |
| [`std:validation`](../stdlib/packages/validation/validation.ai) | Required text, inclusive bounds and generic membership returning typed results. |
| [`std:files`](../stdlib/packages/files/files.ai) | Copy text or read paths in order using explicit `read` and `write` ports. |
| [`std:http`](../stdlib/packages/http/http.ai) | GET and JSON POST via `send`; return errors for non-2xx responses. |

File and HTTP ports require replay data or an embedding host that supplies
them. The CLI grants no ambient file or network access to these functions.

`std:` packages resolve offline. Use a concrete wrapper to call a generic
function from JSON, for example `names(xs:[S]):[S]=lists::unique(xs);`.

```sh
./ai add std:toon --project ../report
./ai run ../report toon::encode '[["blue","05","a,b"]]'
./ai run ../report toon::decodeInts '["[2]: 42,-7"]'
```

The string returned by `encode` is `[3]: blue,"05","a,b"`. The CLI
JSON-escapes it on stdout. Both readers return `none` on a type, length or
spelling mismatch. Use the exact comma-delimited document without a final
newline. The package handles homogeneous lists; the CLI response codec
also handles nested structures and tables.

## Public catalog

`--registry public` selects `https://ai-lang.thirsch.de/registry` explicitly.
The 0.7.0 catalog build packages the twelve libraries, [order example](../samples/orders/)
and [inventory API](../samples/inventory/).
Use either `std:math` or a pinned registry edition such as `math@0.1.0`
in a project. They share the same package name.

```sh
./ai search --registry public
./ai init ../shop
./ai add orders@0.1.0 --registry public --project ../shop
./ai test ../shop
./ai run ../shop orders::report '[[{"sku":"A","qty":2,"cents":70}]]'
```

The catalog is read-only. Changes require source review and passing inline
tests. `python -m tools.catalog` stages it in `dist/registry` from a checkout.
Use `--registry ./public` for a local folder named `public`.

## Static registry

Try a complete registry round trip in a checkout:

```sh
./ai publish dist/registry --project stdlib/packages/stats
./ai publish dist/registry --project stdlib/packages/text
./ai search --registry dist/registry
./ai init ../consumer
./ai add stats@0.1.0 --registry dist/registry --project ../consumer
./ai run ../consumer stats::sum '[[12,30]]'
./ai fetch --registry dist/registry --project ../consumer
```

`publish` checks the project and runs its examples. It stages the package's
own `.ai` files and manifest in a local directory. Review every source file
before sharing it. Publish one package at a time. Versions are immutable:
use a new three-part version for changed contents. Package names use a
lowercase ASCII letter followed by up to 62 lowercase letters, digits,
hyphens or underscores. Registry dependencies must be exact `pkg:1.2.3`
versions or `std:` libraries; filesystem dependencies are rejected.

Serve this directory unchanged on a trusted static HTTPS host. Set
`AI_REGISTRY` or pass `--registry` to `search`, `add`, `lock` or `fetch`.
Local directories and loopback HTTP are supported for testing. There is
no default remote server. The protocol reads `index.json` (a map of
`name@version` to SHA-256) and `<sha256>.json` (manifest and source texts).
Redirects, user credentials in URLs and packages over 8 MiB are rejected.
No install scripts are executed. Registry operators control the initial
mapping, so review new pins and source code before trusting them.

Commit `ai.json` and `ai.lock`. Ignore `.ai-cache/`. `fetch` restores a
reviewed lock on another machine directly by hash, without consulting the
index. Checks, tests, builds and editor operations use local snapshots.
Corrupt cache entries fail verification. Remove the affected cache directory
and fetch from a trusted source again. Use `add name@new.version.number` to
change a direct version. Only one version of each name can be active.

## Local libraries

For a sibling package `../prices` with its own `ai.json`, use
`ai add ../prices` from inside `report`. The path is relative to the project,
including when using `--project`. For example:

```json
{
  "name": "report",
  "version": "0.1.0",
  "dependencies": {"stats": "std:stats", "prices": "../prices"}
}
```

Replace the library's starter `@main` module with a unique name such as
`@prices`. Packages share the project's module namespace. One package name
must resolve to one directory. The CLI rejects dependency cycles, conflicting
paths and manifest/name mismatches. It follows transitive dependencies once.
Nested directories containing their own manifest are separate packages.
Package discovery excludes `.git`, `.venv`, `node_modules`, `.ai-cache`, `build` and `dist`.
Passing a single source file bypasses project dependency resolution.

## Locking and export

`ai add`, `ai remove NAME` and `ai lock` refresh `ai.lock` for the whole graph.
Review changes before refreshing it. The lock includes dependency versions,
relative paths and SHA-256 hashes of dependency sources. Normal project
commands check those hashes against the same bytes they parse. Editing your
own files requires no lock update. Commit both manifest and lock. Local path
dependencies must also be available on the build machine. Trust the project
and review paths before opening or checking it.

`ai vendor build/src` writes checked modules to a new directory. This is a
portable source snapshot for the PHP runtime or another checkout. The host
supplies the reserved `server` module. To test an export from `report`:

```sh
./ai vendor ../report/build/src --project ../report
php jit/cli.php test ../report/build/src build/report-cache
```
