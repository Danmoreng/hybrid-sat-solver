# Bounded sequential cube-and-conquer

Try two free original Boolean variables, selected from high-incidence candidates by bounded unit-propagation lookahead. Score the smaller implication count over the two values. Form all four assignments to the selected variables. Solve exact conditioned residuals with the same complete CDCL and parity backend. The lookahead supplies a branching heuristic.

A SAT witness is restored and checked on the original. An UNSAT report requires a complete binary tree and independently checked residual proof on every leaf. Limit the speculative conflict work per leaf and fall back to the complete original query if a leaf stays unresolved. Measure total time on one core. Parallelism is a separate experiment.

Compare flat solving, a single separator and four cubes on a two-switch guarded family, matched SAT and UNSAT controls, a one-switch control and ordinary connected CNF. Require an additional certified solve or repeatable 10% savings on the two-switch family. Report the first SAT leaf, checked proof size and any fallback overhead.
