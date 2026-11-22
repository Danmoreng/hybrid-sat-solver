# SAT solver follow-up evidence

The follow-up began with a locked 48-instance public corpus and a measured 24-instance development baseline. Source experiments then used pinned inputs or deterministic generators, fixed budgets, verified assignments and independently checked UNSAT proofs. Each measured work package has a separate commit. Its result note records winning cases, negative controls and the role of the checker.

| Work package | Verified experiments and evidence |
| --- | --- |
| Public development measurement | [48-case corpus protocol](public-benchmark-protocol.md) and [120 development trials at 30 seconds](public-benchmark-results.md) |
| Adaptive plain CNF | [Separate DRAT, input binding and chronological backtracking](adaptive-proof-results.md) |
| XOR kernels and proof handling | [Reversible pivots](xor-pivot-results.md), [sparse and dense lookup](xor-index-results.md), [oversized root blocks](xor-split-results.md), [binary XLRUP](xor-binary-results.md) and the [combined candidate](adaptive-structured-results.md) |
| Weighted arithmetic | [Slack](pb-slack-results.md), [full-adder carry consequences](pb-carry-results.md), [rounded row-pair cuts](pb-cut-results.md) and [bounded multiplier verification](multiplier-polynomial-results.md) |
| Nonlinear algebra | [Disjoint affine factors](anf-factor-results.md), [ZDD storage and ordering](anf-zdd-results.md), and [local Gröbner, BRiAl, F4 and F5 comparisons](anf-cones-results.md) |
| Structural reasoning | [Separator conditioning](separator-results.md), [component model caching](component-cache-results.md), [frontier dynamic programming](frontier-results.md), [signed symmetry](symmetry-results.md) and [source-subset refinement](abstraction-results.md) |
| Search and parallelism | [Parity-aware decisions](algebraic-branching-results.md), [initial DDFW](local-search-results.md), [the 3-CNF walk gate](local-search-gate-results.md), [four checked cubes](cube-and-conquer-results.md) and [equal-core portfolios](portfolio-results.md) |
| Additional representations and search tools | [Shared XNF definitions and bounded resolution](xnf-results.md), [failed-literal probing](failed-literal-results.md), [local interpolation by interface projection](interface-projection-results.md), [Walsh and packed tables](walsh-projection-results.md), and [CPU and GPU packed-row measurements](gf2-gpu-results.md) |
| Public confirmation | [Frozen profile and execution protocol](public-confirmation-protocol.md), [all 144 outcomes at 45 seconds with verification and resource limits](public-confirmation-results.md) |

The principal bounded results justify explicit profiles. The separator and cube methods have distinct gates. On the tested one-switch cases the separator was effective. The wider four-cube schedule helped when two switches jointly exposed the structure. The local walk gate is an input-shape policy, and its strongest evidence is the planted 3-CNF suite. The native XNF encoder defaults to shared definitions. Bounded resolution stays explicit because added resolvents helped one family and raised cost in others.

## Scope and prerequisites

- Exact reproduction of the original private comparison requires its original inputs or generator, expected outputs, reported solver configurations, hardware and timing boundaries. The public and synthetic suites provide separate, reproducible evidence.
- The weighted path uses checked slack, an exact small carry rule, bounded rounded cuts and independently replayed source-to-clausal proof bridges. Unbounded search-time cutting-plane learning and a native VeriPB exchange format are broader research scopes.
- Native finite-field experiments require source data whose semantics genuinely include variables over a field other than GF(2). The measured sources use Boolean variables, integer weights and explicit GF(2) equations.
- The multiplier pilot covers unsigned full-width circuits through eight input bits per operand. Industrial proof formats, large adder replacements and scaling beyond the bounded exhaustive checker belong to a larger arithmetic experiment.
- Gröbner work used the pinned established engines and the existing verified bounded native implementation. The fresh cone comparison favored the simpler native pipeline. Xorcle supplies the tested full native parity-CDCL reference, and the local XNF implementation certifies a bounded resolution rule.
- Exact Boolean factor tables appear in the reverse frontier verifier and the local projection experiments. Packed projection beat the measured spectral variant. General tensor contraction needs a source with a measured contraction-order advantage.
- The GPU trial identified an advantage for large resident batches and a loss after host transfers. A production offload or distributed run needs a solver workload that supplies independent batches and a proof path whose communication cost preserves that advantage.
- Deterministic selection retains the auditable hardware and holdout methodology. Training a learned selector would require more labeled, representative development families under the same proof and timing regime.
- The public runs represent two matched 24-instance splits. The full competition track at its competition limits is a separate resource envelope.
