# M15 · Bounded 4-CNF search and CDCL starting phases

The primary suite locks four independent seeds at each of 686, 725 and 764 clauses over 78 variables. Four fresh mixed-width fixtures and one planted 3-CNF control exercise the application gate. The previously timed `30-random4-near-threshold` is diagnostic. The first diagnostic measurement verifies the original formula and records conflicts, decisions, propagations and restarts. The frozen direct API exposes search propagations. Pinned CaDiCaL with `--stats=3` supplies full propagations and restarts. Conflict and decision counts matched on all 13 diagnostic inputs. The historical case recorded 11,323 conflicts, 13,584 decisions, 180,216 search propagations and 199 restarts.

`--local-search=4cnf-walk` classifies pure width-four inputs with 48–256 variables and clause-to-variable ratios from 8.4 to 10.5. It chooses a literal from an unsatisfied clause with a fixed seed and a deterministic allowance of 240,000 units for initialization, incidence visits and best-assignment copies. A satisfying assignment returns as a complete model. Otherwise CaDiCaL starts as usual.

`--local-search=4cnf-phases` uses the same scan and allowance. If the walk improved its assignment and still has unsatisfied clauses, CaDiCaL uses it for a nominal 64-conflict first phase. If the first search call is inconclusive, it removes the forced phases and resumes the same backend and proof trace. `--local-search=4cnf-resume` is the paired ablation for the extra solve call, with the same start and resumption limits and no supplied phases. The pinned backend may propagate a few additional conflicts before noticing the first-stage cap.

The initially locked independently generated 4-CNF cases all verified SAT. After observing that in the ordinary diagnostic, a separate upper-density set was fixed at 799 and 818 clauses with new seeds. It uses the same executable options and compares independently verified UNSAT as a separate lane. Both use 30-second runs and eleven interleaved repeats per profile. The primary set ran on CPU 4, the upper set on CPU 5. The resume ablation uses three repeats on CPU 3. All profiles in each lane share the input bytes, one fixed core, and the same accounting and verification limits.

## Primary results and ablation

| Profile | Twelve new SAT cases PAR-2 (s) | Four mixed controls (s) | Planted 3-CNF (ms) | Historical diagnostic case (ms) |
| --- | ---: | ---: | ---: | ---: |
| Frozen hybrid | 3.8735 | 0.0530 | 5.7 | 145.7 |
| Ordinary current | 3.8739 | 0.0535 | 5.8 | 146.0 |
| Bounded 4-CNF walk | 3.8777 | 0.0534 | 5.8 | 146.7 |
| Bounded walk and initial phases | 2.3327 | 0.0536 | 5.8 | 140.3 |
| Kissat | 3.9874 | 0.1476 | 58.8 | 393.6 |
| CaDiCaL full | 3.8495 | 0.0483 | 15.6 | 144.6 |

All 1,188 primary trials verified. The 12 fresh SAT targets improved by 39.8% over ordinary current search. The mixed and planted controls were within 5% of the frozen and ordinary paths with full coverage. The ablation verified all 108 trials. Its fresh SAT score was 3.8517 s for ordinary search, 2.9778 s for the resumed walk and 2.3183 s for the phased walk. The resumed walk improved by 22.7% over ordinary search. Supplying the phases lowered that score by a further 22.1%.

[Diagnostic counters](m15-diagnostic.csv) · [Primary trial rows](m15-trials.csv) · [Per-case comparisons](m15-comparisons.md) · [Resume ablation rows](m15-ablation.csv)

## Higher-density UNSAT

| Profile | Ten new UNSAT cases PAR-2 (s) | Sum of verified solver-plus-checker medians (s) |
| --- | ---: | ---: |
| Frozen hybrid | 9.7362 | 16.3775 |
| Ordinary current | 9.7477 | 16.3845 |
| Bounded 4-CNF walk | 9.7584 | 16.3985 |
| Bounded walk and initial phases | 9.6822 | 16.2950 |
| Kissat | 8.6519 | 14.7232 |
| CaDiCaL full | 9.7192 | 15.7542 |

All 660 upper-density trials verified UNSAT. The phase mode changed the ordinary score by 0.7% in this lane. Summing the SAT and UNSAT lanes would yield a gain of 11.8%; the 20% target held on the original fresh SAT series. Retain the improvement as an explicit 4-CNF profile for the successful part of the measured range. The ordinary adaptive default stays in use. Release and ASan/UBSan passed all twelve test targets on the staged implementation. [Upper-density trial rows](m15-upper-trials.csv)

[Primary schedule](../../benchmarks/performance/m15-four.json) · [Diagnostic schedule](../../benchmarks/performance/m15-diagnostic.json) · [Upper-density schedule](../../benchmarks/performance/m15-upper.json) · [Resume ablation](../../benchmarks/performance/m15-resume-ablation.json)

```sh
python3 tools/bench/performance_four.py build/performance/m15-locked
python3 tools/bench/performance_four.py build/performance/m15-upper --upper
cmp benchmarks/performance/m15-four.json build/performance/m15-locked/manifest.json
cmp benchmarks/performance/m15-upper.json build/performance/m15-upper/manifest.json
python3 tools/bench/performance.py run build/performance/m15-locked/manifest.json \
  results/performance-m15 --baseline build/performance/base/hybrid-sat --cpu 4
python3 tools/bench/performance.py run build/performance/m15-upper/manifest.json \
  results/performance-m15-upper --baseline build/performance/base/hybrid-sat --cpu 5
```
