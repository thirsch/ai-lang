# ai-lang for VS Code

Open a trusted local project folder. Install the 0.6.0 CLI on your
PATH or set `ai-lang.executable` to its absolute path in your user settings.
Use **Extensions → Install from VSIX** for the locally built package.
Other editors can start `ai lsp` over stdio. The VS Code extension
continues to use the compiler worker directly.

The extension starts one local `ai check --editor-stream` process per
project. On open, save and after a 300 ms pause in typing, it sends
unsaved text for existing files over standard input. The compiler reuses
unchanged syntax trees and previously checked functions while signatures
stay stable. No temporary source files are written.
Type `module::` for qualified completions, hover over a function to see its
signature, or use Go to Definition. The last valid index stays available
while editing. Check the **ai-lang** output channel for tool errors.
For navigation into bundled libraries, use the CLI from a source checkout.
The single-file CLI extracts library sources to a temporary directory that
disappears when the compiler exits.

`.ai` is also used for illustration files. Use `files.associations` for
workspaces where those files should open differently.
