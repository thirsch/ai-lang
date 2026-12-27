# ai-lang for VS Code

Open a trusted local project folder. Install the 0.4 development CLI on your
PATH or set `ai-lang.executable` to its absolute path in your user settings.
Use **Extensions → Install from VSIX** for the locally built package.

The extension uses `ai check --json` and `ai symbols` on open and save.
Type `module::` for qualified completions, hover over a function to see its
signature, or use Go to Definition. The last valid index stays available
while editing. Check the **ai-lang** output channel for tool errors.
For navigation into bundled libraries, use the CLI from a source checkout.
The single-file CLI extracts library sources to a temporary directory that
disappears when the compiler exits.

`.ai` is also used for illustration files. Use `files.associations` for
workspaces where those files should open differently.
