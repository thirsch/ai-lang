# Editing one function with an AI agent

[Deutsch](ai-workflow.de.md)

After [setup](../README.md#run-your-first-program), give the model
[CORE.txt](../CORE.txt) and the output of:

```sh
./ai ctx examples store::quote
```

The result includes `quote`, its tests, the `load` port, the declarations of
`Line` and `Fault`, and the signature of `bill::total`. It leaves out the
view module and the implementation of `total`.

Try this task:

> In `examples/store.ai`, make an empty ID return `err(bill::Missing(""))`
> before accessing storage. Add an inline test that proves there was no
> external call. Keep the signature and the existing cases.

The new case is `#quote("")=err(bill::Missing(""));`. An omitted replay list
means zero expected calls. If the function still calls `load`, the test fails.

```sh
./ai check examples
./ai test examples
./ai run examples store::quote '["a"]' --replay '[["store::load",["a"],{"ok":[{"qty":2,"cents":70}]}]]'
```

Expect `{"ok":140}` for the last command. If the edit depends on how billing
works, expand the view with `./ai ctx examples store::quote bill::total`.
Edit source files, never the temporary context: a signature ending in `;`
stands for an omitted implementation.

## Verify before writing (0.6.0)

Run this in a checkout or examples ZIP. It leaves the working tree unchanged.

```sh
./ai ctx examples store::quote --budget 350 --json
./ai impact examples store::quote
./ai edit examples store::quote <<'JSON'
{"body":"{id==\"\"=>err(bill::Missing(\"\"));bill::total(load(id)?)}","examples":["#quote(\"\")=err(bill::Missing(\"\"));"]}
JSON
```

`ctx` returns a `revision` of all module texts and 332 UTF-8 bytes of source.
`impact` selects two `quote` and two `show` tests. The edit checks the project,
then executes those four tests plus the new one on the Python VM. A successful
response includes `passed: 5`, `written: false` and a `candidate` revision.
To commit the change to disk, include the original `revision` in the same JSON
object and invoke `ai edit examples store::quote --write`. Re-read context
after a stale revision error. Only one local source file can change per request.
The CLI rechecks the input files before atomic replacement. Serialize writers;
there is no filesystem lock against concurrent external editors.

Use `replace` instead of `body` to replace a unique sequence of tokens in the
body. Whitespace can differ from `ctx`. Partial identifiers, ambiguous matches
and replacements spanning comments are rejected. For example:

```sh
./ai edit samples/orders orders::add <<'JSON'
{"replace":{"old":"previous=case","new":"line.qty>25=>err(\"too many units\");previous=case"},"examples":["#add(Report{units:0,cents:0,bySku:dict()},Line{sku:\"X\",qty:26,cents:2})=err(\"too many units\");"]}
JSON
```

Edits preserve signatures, declared effects and existing tests. The optional
`examples` array contains complete local examples of the target function.
At least one example must be selected. A selected caller can have branches
that skip the edited function. Include a direct regression test and run the
full suite before release.

## Reuse a process

Start `./ai agent examples`. Send one JSON object per line on stdin. Each
response echoes an optional `id` and includes `ok`. On failure, inspect
`diagnostics[0]`. Bad requests leave the worker available for the next one.

```jsonl
{"id":1,"op":"ctx","targets":["store::quote"],"budget":600,"expand":true}
{"id":2,"op":"explain","targets":["store::quote"]}
{"id":3,"op":"impact","targets":["store::load"]}
{"id":4,"op":"edit","targets":["store::quote"],"body":"{id==\"\"=>err(bill::Missing(\"\"));bill::total(load(id)?)}","examples":["#quote(\"\")=err(bill::Missing(\"\"));"]}
{"id":5,"op":"test","targets":["store::quote"]}
{"id":6,"op":"lint"}
{"id":7,"op":"snapshot"}
```

Each proposal starts from disk. Request 5 tests the four original cases.
The worker refreshes changed sources, retains valid checked bodies and
recompiles callers when an inlined callee changes. Caches live in memory.
Writing requires `ai agent examples --write`, `"write":true` on the edit
and the matching `revision`. A worker never grants file or network ports
to tests. `--limit` defaults to 1,000,000 VM instructions per example.
Use trusted projects only: instruction limits do not bound memory, runtime
of individual builtins or parser work.

## Context costs

`--budget` applies to the complete `context` string, including newlines.
Reserve space separately for `CORE.txt`, instructions and JSON framing.
`utf8` counts bytes offline, a conservative upper bound for byte-level BPE.
For exact `o200k_base` counts in a source checkout, install
`tiktoken==0.14.0` and specify `--encoding o200k_base` (worker: `"encoding":"o200k_base"`).
The first use may download the vocabulary. The standalone SDK supports `utf8`.
All requested functions, examples and required declarations are mandatory.
If they exceed the budget the response reports `required`. With `--expand`
the compiler tries direct callees, then callers in name order, breadth first.
It counts the complete candidate each time, including shared declarations.

## Select checks and repair punctuation

```sh
./ai snapshot examples > before.json
./ai explain examples store::quote
./ai lint examples
./ai impact examples --since before.json
./ai test examples --since before.json --json
./ai test examples --affected store::quote --vm --json
./ai fix examples
```

Save a snapshot before editing. Unchanged declarations select zero tests.
Analysis follows reverse references through callers, type declarations,
variants, generic specializations, effects and inline examples. Deletions
trigger the full suite. Explicit roots and `--since` are mutually exclusive.
All backends check the entire project before selecting examples. `lint`
lists functions without direct examples. `fix` tries one punctuation insertion
at the syntax error. It requires a unique well-typed repair and a passing
suite; `--write` applies it. CLI errors exit nonzero; stream failures are per
request. `ai.impact` and `ai.explain` also work as LSP commands on unsaved files.
