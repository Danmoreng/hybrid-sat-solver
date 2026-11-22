# M2 circuit experiment

The hypothesis is that sharing duplicate logic and simplifying small reconvergent cones reduces CNF construction and search on combinational equivalence and fixed-output queries. The control uses the same full query and backend with structural passes disabled. Compare structural hashing, inexpensive exact rewrites, and bounded SAT sweeping with the pinned ABC synthesis flow plus the same CaDiCaL backend.

Use one logical CPU. Preflight a screening budget of at most 15 solver core-minutes. Charge translation, structural processing, external synthesis, witness reconstruction and proof production to the source-pipeline time. Check SAT on the original circuit and check UNSAT through both an independent semantic miter and the emitted CNF's certificate. Keep all results, including transformations whose miter validation times out.

Use exhaustive evaluation for small encodings, including complemented edges, signed XOR and positional ITE, duplicate cones, reorderings and malformed or unsupported AIGER. Keep an optional pass disabled by default until a repeatable end-to-end improvement is measured on a target family. Evaluate the cost of each pass separately.
