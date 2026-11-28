# Hybrid SAT Solver Performance Plan

**November 22, 2026 · Follow-up to M12 · Eight planned experiments, M13–M20**

The next release should prove arithmetic circuit equivalence with short, independently checkable certificates and return more verified answers per compute hour on previously unseen CNFs. The first implementation targets an 8×8 multiplier comparison. M15 and M16 offer the quickest opportunities to improve the current 30-case suite.

## Baseline and comparisons

The reference is commit `2b88ce6`, with measured release SHA-256 `040dd6ca66f4eaeea014376a88ca131628089afa7d0376cfd185ccfb3298a537`. On 30 identical CNFs, the sum of per-case medians is 397 ms for Hybrid and 8,413 ms for Kissat. With independent verification, the sums are 2,981 and 13,605 ms. Hybrid wins 14 of the 30 individual comparisons. On four public competition formulas, each solver verifies one case under a 60 s limit. These results support separate release metrics for structured and public inputs. [Individual measurements](docs/cnf-recovery-trials.csv) · [Earlier experiments](docs/follow-up-evidence.md)

Before changing code, collect any missing reference values for the baseline on the same 30 CNFs. Compare every quick iteration against the frozen release and a variant with the technique disabled. For the release, give the same input bytes to **Kissat 4.0.4, CaDiCaL 3.1.0 with full model output, and CryptoMiniSat 5.18.0**. For parity cases, test CryptoMiniSat's default and documented Gaussian-elimination configurations. Compare native XOR and AIGER inputs separately from their original sources. Include ABC in the AIGER comparison. [Pinned versions](dependencies.lock.json) · [Existing profiles](tools/bench/profiles.py)

## M13 · Prove arithmetic equivalence with short certificates

**Experiment.** Build an array multiplier and a Wallace multiplier with the same unsigned inputs. A miter asks whether any output bit differs. Compare 6×6 and 8×8 first against the existing polynomial pilot and ABC, then compare 16- and 32-bit ripple-carry and prefix adders. Recognize partial products and carries automatically in the normal circuit path. Produce checkable replacements for locally equivalent subcircuits and give any remaining differences to CaDiCaL. The local proof must cover the original miter and all input bits. [Earlier multiplier pilot](docs/multiplier-polynomial-results.md) · [Existing carry rule](docs/pb-carry-results.md)

**Acceptance criteria.** Be at least 2× faster than the existing circuit path with verification on both frozen multiplier sizes, or verify a previously unresolved case. Report the existing pilot's time too. Swapped carries and an error triggered by only one operand pair must produce valid counterexamples. Use the exhaustive small-width checker as the oracle.

## M14 · Reduce process startup, parsing, and proof-output costs

**Experiment.** The pigeonhole case takes about 4.60 ms end to end, of which 0.16 ms covers the recognized refutation and proof output. Capture timestamps in the parent process and solver for startup, parsing, hash binding, backend construction, proof finalization, and model return. Reduce the largest cost in the normal CLI first. Also try batching inputs in one process with fresh solver state for each input. Run the same mixed list in different orders and check the next job after an input error. [Timing data](docs/cnf-recovery-trials.csv) · [Existing proof profiles](docs/adaptive-proof-results.md)

**Acceptance criteria.** On short cases, save at least 20% in cold end-to-end time or double batch throughput. Report both measures separately. The batch test must return the same verified answers as separate processes, including when assumptions vary, SAT alternates with UNSAT, and proof files differ.

## M15 · Improve search on random 4-CNF

**Experiment.** `30-random4-near-threshold` accounts for 146 of 397 ms, with about 140 ms spent searching. First measure conflicts, decisions, propagations, and restarts on independently generated 4-CNFs near the same clause density. Test three variants against the current CaDiCaL configuration: ordinary search, a short local search with a fixed work budget, and using the best assignment found as initial CDCL phases. Use the earlier local-search experiment as the planted 3-CNF control. [Generator parameters](benchmarks/analogue30.json) · [Earlier 3-CNF experiment](docs/local-search-gate-results.md)

**Acceptance criteria.** Reduce verified PAR-2 by at least 20% on a prespecified series of fresh 4-CNF seeds across several densities. Break out SAT and UNSAT results. The 146 ms instance serves as a diagnostic. Fresh seeds and mixed-width controls determine whether to keep the change.

## M16 · Merge duplicate subcircuits before backend loading

**Experiment.** `13-duplicate-equivalence` takes about 52 ms. In the measured run, input processing took about 11 ms and backend loading about 21 ms. The AIGER path already supports structural hashing. For plain CNF, identify fully defined identical gates and exploit their equivalence before backend loading. Start with exactly matching operands and polarities. Justify each merge with checkable equivalence and retain the mapping to original variables. [Circuit optimizer](src/circuit/optimize.cpp) · [Original-circuit results](docs/m2-results.md)

**Acceptance criteria.** Save at least 30% of cold solver time on fresh miters with duplicated subcircuits and reduce total time including verification. Measure loaded clauses and proof bytes. Use near-duplicates with an inverted signal and circuits without duplicates as controls.

## M17 · Recover circuits from mixed CNF

**Experiment.** The current recognizer needs full coverage by signed AND definitions and at most 17 free variables. Add complete XOR and multiplexer definitions first. Then simulate a partial cone and initially pass only its input assignment to CDCL as a search hint. Keep extra clauses in the complete formula and check every SAT model against all original clauses. Measure the three changes separately. [Current recognizer](src/circuit/recover.cpp) · [Existing width comparison](tools/bench/recovered_circuits.py)

**Acceptance criteria.** Reduce verified PAR-2 by at least 25% relative to the current AND recognizer on newly generated mixed cases. Also try renumbering variables, flipping signs, and shuffling clauses. Missing definition clauses, cyclic candidates, and a contradictory residual clause exercise the complete-solver fallback.

## M18 · Use small recovered circuits for UNSAT

**Experiment.** Bit-parallel search quickly supplies SAT witnesses. A sweep with no witness returns to CDCL. For completely recovered CNFs with small input support, split the assignments into disjoint subspaces using a few primary inputs. Derive a backend-certified exclusion clause for each empty subspace and combine them into a checkable proof for the original CNF. Start with 8–12 inputs, then scale to 17. Include the work for all branches and merging. [Existing cube experiments](docs/cube-and-conquer-results.md) · [Bit-parallel evaluation](src/circuit/packed.cpp)

**Acceptance criteria.** Verify at least one additional UNSAT case at the same limit, or be at least 2× faster with verification on fresh small-width UNSAT circuits. A miter with exactly one satisfying assignment checks completeness of the split. If proof size and checking time grow faster than the search savings, keep the method experimental.

## M19 · Prove parity contradictions from graph structure

**Experiment.** In a Tseitin graph, each edge variable occurs in exactly two vertex equations. XORing the equations of a connected component with odd total charge leaves the contradiction `0 = 1`. Recognize this special case from checked equations and pass their provenance directly to the existing XOR checker. Compare against existing Gaussian elimination and CryptoMiniSat with parity processing enabled. Earlier pivot-index changes had little effect on total time. [XOR implementation](src/algebra/xor.cpp) · [Pivot comparison](docs/xor-index-results.md)

**Acceptance criteria.** Improve on the current parity path by at least 25% including verification on fresh graphs over a range of sizes. Report cold and internal times from M14 separately. Even charge, multiple components, and a variable with a third occurrence test applicability. The general parity path remains available on the controls.

## M20 · Allocate the single-core budget according to observed progress

**Experiment.** Verified coverage is the main constraint on public cases. Use development data to identify when a short specialist attempt pays off. Compare the existing selector, the new module always enabled, and a bounded attempt with early exit based on observed work. Signals include complete gate coverage, usable parity equations, and improvement during local search. Selection, preprocessing, discarded work, and subsequent CDCL share the same core and time limit. [Existing selector](src/policy.cpp) · [Public comparisons](docs/public-confirmation-results.md)

**Acceptance criteria.** Check the chosen configuration on reserved public instances. Aim for one additional verified case with at least equal total coverage and lower PAR-2, or at least 10% lower PAR-2 at equal coverage. Report answers and timeouts by family. A small number of completed cases limits conclusions to the sample.

## Execution and release decision

1. **Freeze the measurement baseline.** Prespecify target and control families, seeds, input hashes, profiles, limits, and core-second budgets. Use the 30 existing local cases and previously evaluated public cases as regression tests. Reserve fresh disjoint IDs for confirmation and open them only after freezing the configuration. For M13, fix the same output bits and operand widths for each circuit method.
2. **Run M13–M16 first.** M13 answers the main technical question and M14 establishes the measurement floor for small inputs. M15 and M16 together address about half of the current suite runtime. Then develop M17 and M18 independently, compare M19 against the frozen parity path, and combine successful variants in M20.
3. **Use uniform scoring.** Run structured tests on one assigned core with 30 s per trial and at least three alternating repetitions. Use at least eleven repetitions for selection on millisecond-scale cases. Public pilots start at 60 s and a budgeted confirmation uses 300 s. Each verified trial contributes solver time and each other outcome contributes twice the solver limit. Sum per-case medians for suite PAR-2 and report checker time separately. The public confirmation budget is at most 24 cases × 5 profiles × 1 trial × 300 s, or 36,000 solver core-seconds. Budget additional CryptoMiniSat profiles and checking separately. For timing ratios, divide reference time by candidate time. Report each case against Kissat and the fastest independently verified external reference, and score each solver on its own trials for the suite.
4. **Justify adoption.** The percentage targets are proposed decision thresholds. For the default path require a confirmed gain on fresh targets, valid models and proofs, passing Release and sanitizer tests, and at most 5% higher PAR-2 on the named controls at equal or better coverage. Repeat borderline or noisy results. Record inputs, opt-out flags, raw times, verification costs, negative results, and the decision for every milestone.

The Frobenius table identifies interesting benchmark families. A direct comparison needs the original instances or a generator with verifiably identical output, plus the original queries and timing boundaries. Independently generated array/Wallace, Tseitin, and other instances remain labeled as local comparisons. [Recorded details and prerequisites](benchmarks/tweet_reproduction.template.json)
