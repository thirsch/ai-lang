# Editor and debugger guide

## Connect an editor

Configure an LSP client for `*.ai` files with command `ai lsp` and stdio
transport. Start one process per trusted project. The server uses the
client's `rootUri` or the current directory. `ai lsp /path/to/project`
overrides both. Run `ai fetch --registry public` first if the project
uses the public catalog and the cache is empty.

Example for Neovim 0.11+ with `ai` on `PATH`:

```lua
vim.filetype.add({ extension = { ai = "ailang" } })
vim.lsp.config("ailang", {
  cmd = { "ai", "lsp" },
  filetypes = { "ailang" },
  root_markers = { "ai.json", ".git" },
})
vim.lsp.enable("ailang")
```

The server accepts full-document changes, including new files under the project root, and
uses UTF-16 positions. It reports the first compiler error and clears
it on recovery. Type `module::` for completions. Hover and Go to Definition
use declarations in the project index. Document symbols list public
declarations. Local variables have no separate symbol index. While a file
is incomplete, navigation uses the last successful snapshot.

An agent can send this `workspace/executeCommand` request after initialization:

```json
{"jsonrpc":"2.0","id":7,"method":"workspace/executeCommand","params":{"command":"ai.context","arguments":["store::quote"]}}
```

The result is the same compact source as `ai ctx examples store::quote`,
including unsaved changes in an open `examples` project. Add `bill::total`
as another argument to include its body. The command refuses stale context
when the compiler reports an error. It never writes files or runs user code.
`ai.impact` and `ai.explain` take the same list of qualified symbols and
return structured results for the current snapshot. For budgeted context,
in-memory proposals and targeted verification, see the [agent workflow](ai-workflow.md).

## Debug a function

From the checkout or examples ZIP:

```sh
./ai debug samples/orders orders::report '[[{"sku":"A","qty":2,"cents":70}]]' -b orders::add
```

The debugger stops before `orders::add` runs. Enter `locals` to see the
current report and line, `where` for callers and `continue` for the result:

```json
{"ok":{"units":2,"cents":140,"bySku":{"A":140}}}
```

Without `-b`, execution stops on entry. Repeat `-b` for more breakpoints.
The debugger follows source line changes in the reference interpreter.
Keep intermediate expressions on separate lines when stepping through
a calculation. Only executable expression lines can trigger a line stop.

| Command | Action |
|---|---|
| `break orders:12`, `break orders::add` | Stop at a module line or function entry. `break` lists all stops. |
| `clear orders:12`, `clear` | Remove one or all breakpoints. |
| `step`, `next`, `finish` | Enter a call, advance at this depth or return to a caller. |
| `locals`, `print cost`, `where` | Inspect data and the active call stack. |
| `continue`, `quit` | Resume or stop without printing a result. |

Prompts and inspection output go to stderr. Only the completed JSON result
goes to stdout. This also works with scripted commands:

```sh
printf 'where\nlocals\ncontinue\n' | ./ai debug examples store::quote '["a"]' \
  --replay '[["store::load",["a"],{"ok":[{"qty":2,"cents":70}]}]]' -b bill::total
```

Expect `{"ok":140}`. External calls must match replay steps in order.
The debugger has no live host access, expression evaluation command or
native debugging support.
