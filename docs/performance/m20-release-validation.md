# M20 · Structured regression and final source comparisons

The final executable has SHA-256 `e2cfbc1d4b2e2a81a950196f44bc9dc9c1e771e900285396ed4ec4e234dfc0d6`. Release and ASan/UBSan each passed all 12 test targets. The [profile freeze](../../benchmarks/performance/m20-release-freeze.json) is also the identity used in the 300-second public confirmation.

## Identical CNF regression

All 1,932 trials across the original 30 cases verified independently on CPU 4. Six profiles each returned 168 SAT and 154 UNSAT trial results. The two hybrid configurations differed by 5.36% in solver PAR-2 and covered the same instances. Checked totals include complete witnesses and proofs.

| Profile | Sum of solver medians (s) | Sum of solver-plus-checker medians (s) |
| --- | ---: | ---: |
| Frozen hybrid | 0.490244 | 3.797010 |
| Bounded schedule | 0.516529 | 3.782114 |
| Kissat | 10.830003 | 18.418287 |
| CaDiCaL full | 19.272093 | 23.392717 |
| CryptoMiniSat default | 31.753887 | 33.494873 |
| CryptoMiniSat parity | 8.680914 | 10.469251 |

The frozen profile's equivalence, arithmetic and hash families took 79.83, 35.75 and 36.87 ms. The bounded profile used 98.06, 44.20 and 44.55 ms. The largest increase was the historical duplicate-equivalence input, with 61.91 to 80.06 ms. The Tseitin family improved by 12.3% within this match. The structured control comparison favors retaining the frozen scheduling behavior as the default. [Regression lock](../../benchmarks/performance/m20-regression-bounded.json) · [Trial rows](m20-regression-trials.csv) · [Per-case comparisons](m20-regression-comparisons.md)

An independently shuffled repeat matched the two hybrid profiles on CPU 1 after that core's public shard finished. All 644 outcomes verified. The frozen profile scored 0.513271 s and the bounded profile 0.548693 s, a 6.90% increase. The same three families again incurred the largest relative costs. The repeat exceeds the 5% default-adoption limit with unchanged coverage. [Repeat lock](../../benchmarks/performance/m20-regression-repeat.json) · [Repeat trial rows](m20-regression-repeat-trials.csv) · [Repeat comparisons](m20-regression-repeat-comparisons.md)

## AIGER source lane

The final build repeated the [M13 locked source schedule](../../benchmarks/performance/m13-arithmetic.json) on CPU 2. All 200 circuit pipeline outcomes and the six polynomial equivalence outcomes verified. The 22 polynomial mutant runs were inconclusive. Each circuit solver found the two kinds of counterexample on every scheduled run. For the 6×6 and 8×8 miters, verified totals were 101.98 and 101.62 ms with the arithmetic pass, 904.67 ms and 14.454 s with it disabled, and 1.333 s and 21.361 s via ABC. [Trial rows](m20-aiger-trials.csv) · [Comparisons](m20-aiger-comparisons.md)

## Native XOR source lane

The four profiles received identical native rows on CPU 3. Of 276 trials, 273 independently verified. The three timeouts were the frozen Gaussian solver on the 260-vertex case. The same case verified in a median of 5.83 ms solver time and 79.41 ms with checking on the direct graph path. CryptoMiniSat default took 49.95 and 55.03 ms respectively, and the documented Gaussian profile took 49.23 and 53.90 ms. The complete native suite PAR-2 sums were 0.053 s direct, 0.253 s CryptoMiniSat default, 0.250 s CryptoMiniSat parity and 60.050 s frozen. [Source lock](../../benchmarks/performance/m20-native-source.json) · [Trials](m20-native-trials.csv) · [Comparisons](m20-native-comparisons.md)
