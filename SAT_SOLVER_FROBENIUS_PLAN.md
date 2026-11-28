# M21–M32 Implementation Plan for the Public Frobenius Benchmarks

**November 27, 2026.** Twelve sequential experiments measure how much faster Hybrid SAT Solver can become than Kissat on identical CNFs and how much of the published Frobenius lead it can close on the same task and input format. Start with the SHA series, then address the unresolved cases in the 30-case mixed suite. This plan follows the [M13–M20 performance plan](SAT_SOLVER_PERFORMANCE_PLAN.md) and its [release decision](docs/performance/m20-release-validation.md).

## Starting measurements

| Measurement | Hybrid SAT Solver | Reference |
|---|---|---|
| Public 64-round SHA-256 CNF, 300 s per case | 15/32, solved at 1–14 and 17 bits | On the author's machine, Kissat solved 15/32 and Frobenius 32/32 |
| Same series in binary AIGER with output 0 required to be 1 | 14/32, three timeouts at 15–17 bits | Frobenius solved 32/32 |
| Isolated 12-bit CNF on the laptop | 7.355 s | Local Kissat 4.0.4 took 42.148 s. The author's Kissat took 21.92 s and Frobenius took 109.71 ms in the tweet and 43.27 ms in the update |
| 30 published mixed CNFs, one run per case at 30 s | 22/30 verified, 510.03 s summed PAR-2 | Local Kissat verified 24/30 at 415.56 s. It also solved F2-1024 and 17-round SHA with 16 free bits |

The author used a Ryzen 9 5950X and local measurements used a Core i7-8750H. On four identical CNFs, local Kissat took 1.84–2.03× as long. At 12 bits, the local speedup over Kissat was 5.73×. The author's speedup was about 200× in the tweet and 507× in the later table. The 61,400× figure in the tweet is an asymptotic model estimate. The old mixed table and the current files match all 30 names and 19 variable counts. [Recorded baseline](benchmarks/frobenius/README.md) · [Tweet table](https://github.com/lukehutch/SAT-benchmarks/blob/3206f869d2c591ee3630535b2dc797ea13150475/sha256-64r-nonce-scaling/README.md) · [Updated table](https://github.com/lukehutch/SAT-benchmarks/blob/96b57c7b7e3ed8261f5b647f6253edf97d0c2528/sha256-64r-nonce-scaling/README.md)

## Setup and measurement protocol before M21

1. **Preserve the reference.** The baseline revision is `17369d0e5d279021133341c14373955bbde4decc` and the measured release SHA-256 is `e2cfbc1d4b2e2a81a950196f44bc9dc9c1e771e900285396ed4ec4e234dfc0d6`. Save the binary separately before rebuilding. In a fresh workspace, build that revision separately and record the compiler, options, and resulting hash. Build the candidate with the existing CMake presets and pinned dependencies. [Build and test](README.md) · [Dependency versions](dependencies.lock.json)
2. **Preserve inputs and runners.** The sparse benchmark checkout is under `.deps/lukehutch-SAT-benchmarks`. In a fresh workspace, check out [the benchmark repository](https://github.com/lukehutch/SAT-benchmarks/tree/96b57c7b7e3ed8261f5b647f6253edf97d0c2528) at `96b57c7b7e3ed8261f5b647f6253edf97d0c2528`. Unpack 32 files per format from `sha256-64r-nonce-scaling/{cnf-converted,aig-orig}`. Match the 30 mixed CNF names in the [transcribed table](benchmarks/frobenius-reported-ms.csv) to the `cnf-converted` directories of the eight families. Record the compressed Git blob ID and unpacked SHA-256. The existing measurements under `results/frobenius-nonce-96b57c7/` are local and ignored by Git. Record the manifest, reproducible invocation, and compact baseline table in versioned files. If local logs are unavailable, start with the four control pairs and the baseline figures above. [Versioned runner](tools/bench/frobenius.py) · [Process runner](tools/bench/process.py) · [Profiles and verifiers](tools/bench/profiles.py)
3. **Match the work per run.** The current CNF flags are `--policy=adaptive-pivot --proof-format=auto-binary --xor-split=root --cdcl-chrono=backend --local-search=adaptive`. For AIG use `--aiger --copt=rewrite --expect 0=1`. Public SHA requires SAT witnesses. Both solvers produce independently checked UNSAT certificates in the mixed suite. Compare the reference and candidate with each option on and off, then compare the winner to Kissat 4.0.4. Alternate the order, use the same physical core, and run decision trials sequentially. Measure process start through output and report verification time separately and in the total. Kissat from AIG must start from the same AIG and include conversion plus search. Compare CNF solvers on identical published CNF bytes.
4. **Use short iterations on the laptop.** Start with 2, 8, 11, and 12 bits plus a boundary case for the particular experiment. Allow at most 10 s per solver trial and about five core-minutes per pilot. Timeouts provide only bounds. Confirm positive signals at 30 or 60 s. Run three repeats for quick decisions and at least eleven paired repeats for millisecond-scale or close results. Reserve the 300 s full SHA ladders and the 30-case suite for the frozen final candidate. Reuse matching valid reference trials. Make long runs resumable.
5. **Check generalization.** Set development and holdout cases, seeds, and hashes before tuning. The 32 public SHA cases share one planted nonce. Add fresh messages, different unknown bit positions, and independently drawn nonces. Include witnesses early, midway, and late in the enumeration order. The solver must receive no hints from filenames, comments, variable names, the known public nonce, or sibling formats. For CNF SAT, check the full original model. For AIG, evaluate the witness inputs on the original circuit. Recompute the digest independently for SHA. UNSAT requires an accepted proof. [Model checker](tools/validate/model.py) · [Circuit checker](tools/validate/circuit.py) · [Proof checker](tools/validate/component.py)

## Experiment sequence

Start each experiment from the latest confirmed state. An independent opt-out and a recorded negative result are valid outcomes. When a target is missed, record the bottleneck and the state for the next experiment. For a later stage built on an experimental predecessor, measure both stages together and the marginal effect of the new stage. The figures below are acceptance thresholds.

### M21 · Allow bit-parallel search on large circuits with few inputs

At 14 bits the AIG log shows 109,170 live gates, zero evaluated batches, and about 209 s in CDCL. The current search caps the graph at 100,000 nodes, support at 17 free inputs, and work at 12 million node visits. Count the rejection reason, actual support, batch width, and work separately. First raise only the node cap at fixed work, then try a limit based on graph size and available time. Fall back to the current search when the budget expires. Partial enumeration without a witness provides no UNSAT evidence. [Bit-parallel search](src/circuit/packed.cpp)

**Acceptance criteria.** On 8-, 11-, and 12-bit AIGs and fresh nonces, record tested assignments, hits, and total time. Aim for a median paired speedup of at least 2×. Test fallback on a wide circuit with many free inputs and on contradictory output requirements.

### M22 · Evaluate AIG directly before constructing CNF

The main AIG path currently constructs the CNF before bit-parallel search. On ordinary SAT calls, try to find a verifiable circuit witness first. If that fails, encode the same optimized circuit once. Honor existing CLI contracts for explicit exports, assumptions, multiple output requirements, and proofs. Measure reading, rewriting, encoding, and search separately. [CLI order](src/main.cpp) · [Encoding](src/circuit/query.cpp)

**Acceptance criteria.** Reduce cold total time by at least 15% against M21 for fast witnesses from 2 bits with the same search order. When no witness is found, produce the same requested CNF or a valid proof. Record RSS and fallback costs.

### M23 · Evaluate circuits with compact storage

For repeated evaluation, construct one topologically sorted instruction list. Compute the last use of each wire and reuse freed slots. Prepare compact operand indices and polarities. Test slot reuse first, then grouping by gate type where dependencies allow. Use the current evaluator as an oracle. [Graph and gate semantics](src/circuit/circuit.hpp) · [Existing evaluator](src/circuit/packed.cpp)

**Acceptance criteria.** On the same assignment interval, achieve at least 1.5× the throughput on two large networks and improve total time with setup at 12 or 14 bits. Use differential checks on random DAGs, reused and inverted wires, and constant outputs.

### M24 · Evaluate bit-parallel batches with AVX2

The wide variant processes eight 64-bit words per gate. Check optimized machine code for existing auto-vectorization. Then compare explicit AVX2 AND, XOR, and selection against the best portable kernel. Dispatch once per process by CPU capability. Test setup, final group masking, and recovery of the first satisfying assignment separately. [Evaluation and witness extraction](src/circuit/packed.cpp)

**Acceptance criteria.** Compare equal assignment intervals with the portable kernel as a control. Aim for at least 1.4× throughput and at least 20% less total time at two widths of at least 12 bits. State where setup pays for itself on short runs.

### M25 · Evaluate constant subcircuits once per assignment block

Determine each wire's dependency on free inputs. For a block with a common prefix, compute the constant wires once. Evaluate the varying gates with the existing batch kernel. A second variant updates only affected wires on each prefix change. Include storage and bookkeeping costs. [Circuit optimizer](src/circuit/optimize.cpp)

**Acceptance criteria.** Compare active gates and time for a fixed assignment interval on SHA and a structured adder. Aim for at least 25% less time with setup on fresh inputs. Networks where all wires quickly depend on all inputs serve as overhead controls.

### M26 · Recover executable circuits from large mixed CNFs

Mixed recognition currently caps input at 8,192 variables and 120,000 literal entries. The public 12-bit CNF already has 43,603 variables. Build a compact clause index for complete gate definitions, orient them deterministically, and check their topological order. Scale the existing XOR, AND, and MUX patterns first. Add patterns only for counted uncovered clauses. Log driver conflicts, residual clauses, recognized primary inputs, peak RSS, and setup time. Reconstruct all auxiliary variables and verify each candidate against the original CNF. [Mixed recognition](src/circuit/recover.cpp) · [M17 results](docs/performance/m17-mixed.md)

**Acceptance criteria.** Find 12-bit CNF witnesses after shuffling clauses and permuting variables. Aim for at least 2× against the paired current CNF and a greater advantage than the existing 5.73× over Kissat on the unpermuted file. A missing definition and a contradictory residual clause test false candidates and fallback.

### M27 · Recover word operations from the gate network

Group recurring 32-wire patterns using wiring and carry chains. Try rotations or permutations, word XOR, and addition modulo 2³² in that order. Verify patterns against the local gate equations. Build the portable 32-bit evaluator across independent assignments first, then compare the vector kernel. Retain the existing evaluator for other wires. Accept graphs recovered from AIG or CNF. [Gate optimizer](src/circuit/optimize.cpp) · [Existing arithmetic recognition](src/circuit/arithmetic.cpp)

**Acceptance criteria.** Record covered gate fraction, setup, and throughput per pattern. Aim for at least 2× throughput over M24/M25 on the same interval and at least one additional verified SHA case at 30 s. Check new messages and adders with altered carries, rotations, and inverted bits against the base evaluator.

### M28 · Use output requirements earlier in search

Propagate forced output values backward through AND, XOR, and MUX where values are logically determined. For an output that conjoins multiple requirements, evaluate them separately and mask out eliminated assignments. Skip a later cone only when the entire batch is excluded. Test backward propagation and early exit independently first. [Output query construction](src/circuit/query.cpp) · [Batch evaluation](src/circuit/packed.cpp)

**Acceptance criteria.** Measure skipped gates and mask overhead on fresh SAT cases and contradictory mutants. Aim for at least 20% less total time at two sizes, valid witnesses, and a checkable UNSAT fallback. Exhaustively enumerate small circuits with multiple output requirements.

### M29 · Solve fully affine CNFs by back substitution

Local Kissat takes 7.31 s on F2-1024 and Hybrid exceeds 30 s. First collect statistics from existing XOR recovery. Identify the clauses bound to complete parity definitions and fixed outputs. Compare sparse elimination with back substitution and packed GF(2) rows at higher density on fully affine components. Pick consistent free variables, reconstruct auxiliaries, and validate the full model. Reuse pivot and certificate logic. [XOR kernel](src/algebra/xor.cpp) · [XOR certificates](src/xor_certificate.cpp)

**Acceptance criteria.** Solve F2-1024 three times below 7.31 s and beat Kissat in a fresh direct pair. F2-4096 below 30 s is the next target. Test fresh permuted affine systems, singular systems, inconsistent right-hand sides, and an extra nonlinear clause. Report fill, memory, and model verification.

### M30 · Certify Tseitin contradictions in public CNFs

Both solvers timed out at 30 s on the 120- and 300-node cases. First measure the existing degree-two option on those CNFs. If recognition fails, use row provenance to check whether auxiliary variables from parity chains obscure incidence. Combine local definitions with documented XOR row additions and derive the existing component proof from the original clauses. If the current option works, test targeted activation and its cost. [M19 implementation and limits](docs/performance/m19-parity-graph.md) · [Verifier](tools/validate/xor_certificate.py)

**Acceptance criteria.** Complete at least one of the two unresolved cases below 30 s with an independently checked proof. Test even charge, disconnected components, and an edge with a third occurrence. Report solver time, proof size, and checker time separately.

### M31 · Apply the multiplier equivalence proof to CNF

On the published 8×8 CNF, Hybrid takes 9.86 s and Kissat 6.33 s. M13 solved a related miter with both circuits available in about 10 ms. Recover the output disagreement, both cones, and shared operands from the single CNF. Start at 6×6. Build a checkable bridge from recovered gates to the original CNF, then apply the existing arithmetic proof. Measure recognition, bridge proof, and fallback on an ambiguous miter. [Arithmetic proof](src/circuit/arithmetic.cpp) · [Verifier](tools/validate/arithmetic.py) · [AIG comparison](docs/performance/m20-aiger-comparisons.md)

**Acceptance criteria.** Verify both public multipliers, beat local Kissat in the 8×8 pair, and improve at least 2× over existing Hybrid including verification. A miter with exactly one discrepant operand pair must produce a real counterexample.

### M32 · Split the single-core budget between specialists and CDCL

Compare unchanged release, best specialist at a fixed budget, and selection based on recovered coverage, free bits, measured batch cost, and remaining time. Count the first batches as ordinary search. Reuse setup when switching to CDCL where semantics match. Include the cost of unsuccessful specialist attempts. The earlier bounded selector from M20 missed its adoption target and remains a separate control. [Solver selection](src/policy.cpp) · [M20 confirmation](docs/performance/m20-confirmation.md)

**Acceptance criteria.** Set and freeze thresholds on development inputs. On fresh controls, allow at most 5% higher PAR-2 against release at equal or better verified coverage. Adoption also needs a new verified case or at least 20% better PAR-2 on the predefined target set. A specialist with a demonstrated use can remain explicitly selectable if it misses the threshold.

## Evaluation and closeout

- **Record a decision per experiment.** Include revision, binary hash, flags, input hashes, on/off comparison, core, seed, limits, raw times, SAT and UNSAT verification, and conclusion. Classify each milestone as adopted, optional, or rejected. Repeat close or noisy results in pairs. Add regressions for changed semantics. Run Release and sanitizer tests with the `release` and `debug` presets before adoption.
- **Calculate the speedup over Kissat.** For jointly verified CNFs, compute `local_speedup = local_Kissat_time / local_candidate_time`. Report times, per-case factors, number of wins, and median paired factor. For a timeout use only the bound from its limit. Report verified coverage and summed per-case median PAR-2. As in the public SHA protocol, separately label cases skipped after three consecutive timeouts and score them at twice the limit.
- **Calculate the remaining gap to Frobenius.** For the same fully measured CNF, calculate `remaining_gap = (author_Kissat_time / author_Frobenius_time) / local_speedup`. At 12 bits the starting value is about 35 against the tweet and 88 against the updated publication. Report the gap by version and width. A value of 1 means the same advantage over the corresponding Kissat reference. On AIG, report published and local AIG times directly with hardware. Label measured values, timeout bounds, and model estimates.
- **Evaluate the winner.** Run the 30 mixed CNFs against Kissat with a 30 s limit and verified answers. The initial target is at least 24/30 and lower local PAR-2 than Kissat. Run candidate CNF and AIG through 32 bits with 300 s limits and stop each series after three consecutive timeouts. Complete missing local Kissat CNF references using the same protocol. The initial SHA target is at least 18 verified CNFs and a demonstrated advantage over Kissat at multiple widths. The longer-term target is 32/32. For general default-path changes, the 24 long M20 competition formulas serve as final regressions where short controls justify adoption.

Run M21 through M32 in order and retain the last confirmed build and outstanding milestone for resumption. [Final benchmark report](benchmarks/frobenius/final.md)
