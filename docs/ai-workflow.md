# Editing one function with an AI agent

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
