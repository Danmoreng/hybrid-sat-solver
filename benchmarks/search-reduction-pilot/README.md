# Search-space reduction pilot

The pilot starts from published commit `8a07d89` and pinned CaDiCaL `6b3d70b`. It establishes backend work accounting, isolates the cost of observing XOR variables from inactive matrices, and tests structure-aware frontier ordering. All 249 pilot trials and 60 follow-up proof trials produced independently verified answers. The configurations, input hashes, binaries, measured limits, and failure scoring are recorded with the results. [Pilot design](design.json) · [Executable and host lock](freeze.json) · [Trial CSV](trials.csv) · [Summary by family](summary.json)

## Backend work accounting

Ordinary CDCL now reports conflicts, decisions, search propagations, and ticks. An unsupported backend counter is reported as `-1`. A top-level record with zero backend queries denotes a path that performed no backend search. The staged local-search path counts both `solve()` invocations when it resumes the same backend. Components, separator branches, cube leaves, abstraction refinements, and fallback solves contribute their measured counts to the aggregate.

With `--timing`, each backend construction also emits `cdcl_call` with input and loaded dimensions, remaining irredundant clauses, inprocessing gauges, and separate algebra, load, local walk, search, proof closure and model times. These records measure backend phases. Decomposition, parsing, and packed-evaluator diagnostics retain their own scope. The benchmark harness records solver and checker wall time, memory, proof size, and verification outcome separately.

With counting disabled, the ordinary pigeonhole fixture performed 34 conflicts, 42 decisions and 329 search propagations. Each of the four cube leaves built and queried a backend. The two-round abstraction performed two constructions and two queries. The tests compare the aggregate with the sum of the per-call records. The frozen and instrumented binaries both passed all nine checks in this ablation. [Backend implementation](../../src/backend.cpp) · [Decomposition tests](../../tests/decomposition.py)

The Astra audit independently recomputed 96 published batch-count identities and checked the 664 saved interval count and fingerprint fields. These are arithmetic checks on the published data. [Astra audit](astra-audit.json)

## XOR observation

The opt-in `--xor-observation=active` registers only components that survived initialization. The encoded native XOR constraints and the original CNF still enforce every input row. Active components keep their trail and explanation state if their budget later expires. The test forces one inactive component and checks both a SAT model and an UNSAT query under contradictory assumptions.

On the overflow inputs, 14 matrices started inactive. The opt-in reduced the observed set from 34,816 to 31,232 variables (**10.3%**). The all-observed and active-only arms each verified 12/12 trials. Their checked PAR-2 scores were 3.455 and 3.451 s respectively, and none of the measured overflow SAT calls reported eliminations in these two arms. The small controls had no inactive matrices. The observed-set reduction remains opt-in. CaDiCaL's chronological backtracking was disabled in both wrapper arms and the upstream control. The wrapper used XLRUP and the upstream comparison used DRAT. [Observation implementation](../../src/algebra/propagator.cpp) · [Per-family results](summary.json)

## Structure-aware frontier ordering

The opt-in `--decompose=frontier-ordered` evaluates numeric order, first occurrence, incidence breadth-first order, and its reverse under a shared ordering allowance. The estimator counts the forward live set and prospective state allocation for the actual DP. It includes a separate reverse-checker cost estimate. The DP retains its 12-bit width cap, two-million-unit work budget, and ordinary fallback. The new certificate binds the compact source and contains a checked bijection from traversal positions to component variables.

For an order with at most (w) retained variables, the table uses at most (2^w) entries at each variable. Across (n) positions, (O(n2^w)) entries bound stored reconstruction routes. With (L) literal occurrences and bounded row size, ((n+L)(w+1)2^{O(w)}) bounds the forward work for a supplied order, including relation evaluation. The bounded ordering scan only considers a constant number of candidates. The independent verifier enforces its own replay limits. [Frontier implementation](../../src/decomposition.cpp) · [Width-parameterized SAT background](https://arxiv.org/abs/1108.2385)

On eight renamed path encodings, numeric-order estimated width ranged from 1,149 to 1,687. Structural ordering brought the executed width to 4–6. All 24 ordered trials finished without a backend construction. Both numeric and ordered profiles verified 24/24. Summed case medians came to 0.524 s checked for numeric and 0.697 s for ordered with the reference checker. On the two general controls, the ordered profile rejected the expensive frontier before allocating any DP states. Their checked scores were 0.106 s for numeric and 0.105 s for ordered. The scope and runtime results support an opt-in research route.

## Frontier proof replay

The follow-up isolates replay of identical version-2 proof bytes. The packed checker broadcasts each factor over the combined scope, intersects the integer truth tables, and existentially eliminates the highest variable by taking the union of the two halves. The proof format, source binding, permutation checks, and replay budget have the same semantics. An independent elementary truth-table test checked the broadcasting for every scope subset up to width eight. Integration tests also reject truncated, duplicate, out-of-range and wrongly scoped permutations. [Independent verifier](../../tools/validate/frontier.py) · [Follow-up design](checker-design.json) · [Follow-up trials](checker-trials.csv)

| Fresh UNSAT case | Numeric checked ms | Ordered with reference checker ms | Ordered with packed checker ms | Reference → packed checker ms |
| --- | ---: | ---: | ---: | ---: |
| 720 stages, CNF | 83.11 | 117.23 | 94.39 | 108.06 → 84.96 |
| 720 stages, native XOR | 71.82 | 112.84 | 88.58 | 103.77 → 79.78 |
| 1,120 stages, CNF | 86.74 | 160.45 | 121.65 | 147.77 → 109.17 |
| 1,120 stages, native XOR | 88.79 | 152.27 | 113.29 | 139.89 → 101.25 |

Each median uses five rotated trials. All 60 answers verified and both ordered arms replayed identical proof hashes per input. Packed replay cut checker time by 21–28%. Summed checked case medians for the ordered path fell from 0.543 to 0.418 s, compared with 0.330 s for numeric. The packed verifier is retained. The ordered solver still misses the predeclared threshold for default adoption. The coverage and timing evidence comes from generated structural families. [Checker freeze](checker-freeze.json) · [Fresh input hashes](checker-cases.json)

## Reproduction

Use the pinned dependency build and logical CPU 5 on the reference Ryzen 5 7600. The trials reserved no dedicated SMT isolation. Three rotated pilot repetitions used a 2 s solver cap for telemetry and frontier and 8 s for the XOR stress test. The independent checker had 180 s. Both processes had an 8 GiB address-space cap and a 1 GiB file limit. Solver-only and checked PAR-2 apply a doubled respective allowance to every unsuccessful trial. Family scores sum the per-case medians.

Use commit `6b9c0db` to reproduce the first pilot with the reference verifier. The source-stage mapping and SHA-256 values for all four executable roles are in the freeze. Build each source stage with the same Release preset and copy its executable before advancing. Run the pilot with the four binary paths.

```sh
python3 tools/bench/search_reduction.py prepare /tmp/search-reduction-pilot
python3 tools/bench/search_reduction.py run /tmp/search-reduction-pilot \
  --baseline /path/to/baseline --accounting /path/to/accounting \
  --observation /path/to/observation --current build/release/hybrid-sat
python3 tools/bench/search_reduction.py summary /tmp/search-reduction-pilot
```

Use the current verifier for the follow-up and extract the reference verifier into a fresh directory.

```sh
reference=$(mktemp -d /tmp/frontier-checker-reference.XXXXXX)
git archive 6b9c0db tools/validate | tar -x -C "$reference"
python3 tools/bench/frontier_proof_comparison.py \
  benchmarks/search-reduction-pilot/checker-design.json /tmp/frontier-checker-pilot \
  --candidate build/release/hybrid-sat --reference-checker "$reference/tools/validate/component.py"
```

The initial pilot passed 13/13 Release and ASan/UBSan/LeakSanitizer test targets. [Related work on the lookahead/CDCL cutoff](https://arxiv.org/abs/1402.4465)

## Completed search-space reduction program

The follow-up proceeds from the measured pilot `e84d8cd` to final solver commit `a696fa4`. Each stage has a separately frozen study, direct controls and independently checked models or proofs. The follow-up verified 2,016 solver answers. It also records 40 cube timeouts, six guarded root-only runs that reached the file cap, and 12 full-round SHA attempts that reached the legacy profile's solve limit. The final Release and ASan/UBSan/LeakSanitizer suites each passed 14/14 test targets.

| Work package | Measured outcome and decision |
|---|---|
| 0. Evidence and accounting | The pilot measures backend constructions, queries and cumulative work per route. The following studies keep their own source, input, binary and resource locks. |
| 1. Preserve reusable state | Abstraction and fixed cubes reuse temporary CDCL scopes. The experiments reduced repeated construction in their intended cases and fell short of the checked-time gate. [Abstraction](abstraction-session/README.md) · [Fixed cubes](cube-session/README.md) |
| 2. Order, condition and cache residuals | The pilot's frontier order reduces measured width on renamed path problems. Packed proof replay also reduces checker work. Normalized exact models and a fresh connectivity scan after forced assignments cleared the gain threshold on structured families. [Exact cache](cache-normalization/README.md) · [Conditioned components](conditioned-components/README.md) |
| 3. Split conditionally and certify backdoors | Adaptive splitting bounds probes and verifies the executed tree. Small Horn and 2-SAT backdoors cleared the targeted gate. Checking all 64 leaves of a width-six case cost more than the flat route. [Adaptive cubes](adaptive-cubes/README.md) · [Backdoors](deletion-backdoor/README.md) |
| 4. Certify affine decisions and evaluate XOR maintenance | Pure affine contradictions cleared the checked-time gate and produced shorter independently verified proofs. Scoped reuse substantially reduced sparse elimination work. The mixed experiment reduced the independent domain, with little elapsed-time effect on tested instances. Maintained ternary XOR preserved coverage on a guarded contradiction. [Affine decisions](affine-decision/README.md) · [Scoped batches](affine-batch/README.md) · [Mixed coordinates](affine-reduction/README.md) · [Maintained XOR](xor-scheduling/README.md) |
| 5. Research selection | No additional research extension was selected. Exact normalized repeats already explained the measured cache gains. Affine substitution reduced the number of coordinates on admitted mixed queries but produced no target-family checked-time win. The measurements gave no target family with a checked payoff for automatic interface projection, stronger nonlinear arithmetic, query-driven equivalence sweeps or ANF expansion. |

The new experimental solver profiles remain explicit opt-ins. The final matched-default regression verified the same cases as the published `8a07d89` binary and kept each per-case checked increase below 1.4%. The pinned CaDiCaL, Kissat and CryptoMiniSat comparisons and the separate SHA controls are available with the closing results. [Final regression controls](closing-defaults/README.md)
