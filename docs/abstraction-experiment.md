# Bounded source-subset abstraction and refinement

Start with narrow original clauses and all explicit XOR rows and scoped unit clauses. Run only when this strict relaxation is substantially smaller than the original. Check each lifted model on every original row. Add a bounded batch of violated rows for a spurious witness. An UNSAT proof transfers from a source subset through the existing checked component certificate because every original solution satisfies that subset.

Allow at most four relaxation solves and at most 128 new source rows per refinement. Limit speculative backend conflicts and fall back to the complete original query when the probes are inconclusive. Measure the entire time and certify every final witness or proof independently. Compare the identical backend with abstraction off, and with the existing symbolic component solver.

Use larger distractor formulas with a narrow contradictory core, including a connected version. Test SAT with an initially valid witness, a spurious solution needing refinement, a fallback case and a native parity case. Require at least 10% verified savings on a targeted family and record regressions while keeping the route explicit.
