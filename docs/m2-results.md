# M2 circuit results

The combinational AIGER front end supports ASCII and binary inputs, explicit output assertions, shared-input miters and scoped input restrictions. The complete Tseitin encoder keeps the primary input map fixed. The opt-in passes are structural hashing, constant and signed-gate rewrites with bounded six-input truth tables, SCC equivalences from complete definitions, and bounded simulation-guided SAT sweeping. Only global mismatch UNSAT results permit sweeps to merge. [AIGER format](https://fmv.jku.at/aiger/FORMAT)

Both release and ASan/UBSan passed all five CTest targets. The circuit target performed 1,152 exhaustive primary-assignment-to-CNF comparisons, binary round trips, original-model evaluation, malformed-input tests and independently checked miters. Changing the assumption scope of a proof was rejected.

The source-pipeline comparison used one thread on logical CPU 3, four repetitions, eight fixed circuits and a two-second solver budget. The code was frozen at index tree `505d16c62bab9f5446c60596a5887cb92d93bb13` before adding this report. Timings include parsing, conversion, synthesis stages, solver startup and proof generation. The independent checker reconstructs the expected encoded clauses, checks a DRAT proof of equivalence with the original query and checks the terminal solver proof. Its wall time is recorded separately in the local results.

| Profile | Verified | Median eight-case PAR-2 |
| --- | ---: | ---: |
| Off | 32/32 | 1.90253 s |
| Structural hashing | 32/32 | 0.14892 s |
| Rewrite | 32/32 | 0.13842 s |
| Rewrite and sweep | 32/32 | 0.14204 s |
| Pinned ABC and CaDiCaL | 32/32 | 0.66115 s |

On the 6,000-copy miter, the off pipeline retained 48,007 gates and took a median 1,536.05 ms. Hashing retained 6,007 gates at 87.53 ms. Rewrite reduced the query to a constant at 79.65 ms. ABC reached the same constant in 147.11 ms including its preparation, startup and synthesis. On the 18-bit adder miter, sweeping removed all gates and took 8.71 ms. Rewrite retained 171 gates and took 7.29 ms. Across all sweep trials, 676 candidate pairs produced 480 merges and 196 counterexamples.

The 160 trials verified 40 SAT witnesses and 120 UNSAT results. There were zero timeouts or validation failures. Rewrite passes the target-family gate and remains an opt-in profile. Sweeping removes additional logic on the reassociation and adder cases. Its overhead on the small controls favors keeping it opt-in as well.

The local `results/m2-circuits` directory contains the exact commands, input and binary hashes, circuit and bridge artifacts, source pipeline phases, raw logs and trial records. Build and replay commands are in the [README](../README.md).
