# M16 · Share complete signed AND definitions

The pass indexes the three original clauses defining a signed AND output. In topological order it groups gates by the same signed representative operands and retains a signed alias for each merged output. The ordinary solver receives the rewritten residual. SAT models are lifted to every original variable and checked against the original clauses.

`--cnf-share=exact` emits each alias equivalence and derived replacement clause as a RUP addition to binary DRAT. It deletes substituted source clauses before appending the solver's residual DRAT trace. The preflight reduced the largest fresh miter to one loaded clause and lowered its solver time from 88 to 35 ms. Its proof cost rose to 7.53 s on the separate checker.

`--cnf-share=short` uses a source-bound certificate when two original clauses become complementary units under the derived aliases. The certificate binds the original bytes, supplies both complete signed gate definitions for each merge and identifies the two closing clauses. The two separate replayers check clause membership and walk the merge sequence. The compiled checker is available as `share-proof-check`, and the portable Python replayer is available through the normal component checker. Both checked all three fresh preflight certificates. The timed verifier uses the compiled checker via the same wrapper as the other original-byte proof profiles.

When the short close does not apply, the short profile uses ordinary DRAT preprocessing if at least half of the recognized outputs merge. Other inputs run through the ordinary solver. The two synthetic controls are a miter with one inverted signal and a long chain with distinct gates.

The [initial lock](../../benchmarks/performance/m16-sharing.json) records the original experiment. The [paired short-proof schedule](../../benchmarks/performance/m16-short.json) fixes the same input bytes and includes the exact DRAT approach, the short profile, current and frozen ordinary search, and Kissat. It uses eleven interleaved repetitions on CPU 4 and separate 30-second solver and 180-second checker limits.

## Measurements

| Case | Original / loaded clauses, short profile | Frozen solver (ms) | Short solver (ms) | Frozen verified total (ms) | Short verified total (ms) | Short artifact bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Duplicate 384 | 16,124 / 0 | 21.987 | 14.172 | 171.637 | 88.115 | 158,564 |
| Duplicate 1,040 | 43,676 / 0 | 55.940 | 28.955 | 233.636 | 118.484 | 475,328 |
| Duplicate 1,728 | 72,572 / 0 | 89.639 | 44.977 | 296.088 | 150.510 | 809,779 |
| Duplicate SAT | 51,950 / 72 | 58.622 | 39.989 | 238.006 | 220.230 | 840,870 |

All 385 outcomes were independently verified. The sum of cold solver medians on the four fresh targets decreased from 226.188 to 128.094 ms, a 43.4% reduction. With checking, the sum decreased from 939.367 to 577.338 ms, a 38.5% reduction. The exact DRAT path used 104.888 ms of solver time on these cases and 10.995 s including checking.

The inverted-signal control produced a checked SAT witness. On the distinct-gate control, cold solver time rose from 20.459 to 27.987 ms. The control sum rose 15.3%, above the 5% threshold for a default. On the historical duplicate case, the short profile fell back to ordinary solving after inspecting the definitions. Keep both sharing modes explicit. The short profile exceeds the target on the fresh duplicate-heavy cases, and the exact DRAT mode provides the proof-cost ablation. Release and ASan/UBSan passed all twelve test targets. [Trial rows](m16-trials.csv) · [Per-case comparisons](m16-comparisons.md)

```sh
python3 tools/bench/performance_gates.py build/performance/m16-locked
cmp benchmarks/performance/m16-sharing.json build/performance/m16-locked/manifest.json
cp benchmarks/performance/m16-short.json build/performance/m16-locked/short.json
python3 tools/bench/performance.py run build/performance/m16-locked/short.json \
  results/performance-m16 --baseline build/performance/base/hybrid-sat --cpu 4
```
