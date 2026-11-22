# M9 exact components and bounded symbolic solving

Test whether solving variable-disjoint components improves certified runtime on many small pieces. Use the complete incidence relation, including signed CNF rows, native XOR rows and all assumptions. Compare the same backend without decomposition, exact decomposition with specialized 2-SAT, Horn and affine solvers, and exact decomposition with a bounded ordered BDD fallback for small mixed components.

Certify each retained SAT witness on the original problem. An UNSAT component proof must name original scoped rows and an injective variable map. Check the selected constraints and then the proof over them independently. Include deliberately entangled CNF/XOR cases, wrong-source proof mutations, and bounded exhaustive symbolic checks. Use a fixed single-threaded screening budget. Promote only where measured validated gains meet the existing gate.
