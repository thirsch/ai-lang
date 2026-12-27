# Execution models

The reference interpreter walks a checked syntax tree in Python.
The [development compiler](compiler.md) lowers it to instructions for a
stack VM with explicit call frames, tail calls and instruction budgets.
Both execution paths share typed host ports. The standalone CLI bundles
CPython. The two PHP paths remain optional.

Future work:

1. **Distribution.** Verify standalone builds on multiple operating systems
   and architectures. Publish checksummed binaries with third-party notices.
2. **VM performance.** Measure startup, peak memory and call-heavy workloads.
   Compare with the [existing baseline](benchmarks.md) and add a second VM
   implementation that can run independently of CPython.
3. **Native compiler.** Compile checked programs to machine code for selected
   platforms. Supply a runtime for large integers, decimals, collections,
   tagged values and host ports.

These are design options, not shipped features or a release schedule.
Any new implementation should pass the same test corpus, including error
propagation inside loops, integer precision, deterministic ordering, call
traces and type errors. The specification remains independent of the target.
