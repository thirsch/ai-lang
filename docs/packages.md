# Offline packages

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
modules. Their sources ship with the development CLI. No registry or install
scripts are involved.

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
Package discovery excludes `.git`, `.venv`, `node_modules`, `build` and `dist`.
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
