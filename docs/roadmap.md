# Execution models

Today the reference interpreter walks a checked syntax tree in Python.
The interpreter implements ai-lang semantics; Python supplies its runtime.
The two PHP paths are optional targets. Programs have no implicit `main`.
The host selects a function and supplies its declared ports.

Possible future work, in increasing order of implementation effort:

1. **Standalone distribution.** Bundle the existing interpreter and its
   dependencies into a platform-specific `ai` executable. Users would not
   have to install Python separately.
2. **Bytecode interpreter.** Lower checked functions to a versioned instruction
   set. A virtual machine could load compiled modules, manage call frames and
   enforce execution limits independently of Python or PHP.
3. **Native compiler.** Compile checked programs to machine code for selected
   platforms. Supply a runtime for large integers, decimals, collections,
   tagged values and host ports.

These are design options, not shipped features or a release schedule.
Any new implementation should pass the same test corpus, including error
propagation inside loops, integer precision, deterministic ordering, call
traces and type errors. The specification remains independent of the target.
