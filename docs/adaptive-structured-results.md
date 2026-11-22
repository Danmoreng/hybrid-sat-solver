# Combined adaptive structured results

The combined development profile uses `--policy=adaptive-pivot --proof-format=auto-binary --xor-split=root --cdcl-chrono=backend`. It keeps the original adaptive features and substitutes reversible pivots for trail reductions on selected mixed inputs. It uses bounded root splitting when algebra is active and writes binary hybrid certificates where required.

The measured tree was `65e028217c31b88727ee98444080662334ffd4df`, with four repeats, CPU 3 and a two-second solver limit. The explicit fixed pivot and splitting control used text hybrid proofs. The existing adaptive-auto control used the same format selection with text for hybrid proofs and used the older trail.

| Development lane | Adaptive-auto median PAR-2 | Combined median PAR-2 | Fixed pivot and split | CryptoMiniSat parity |
| --- | ---: | ---: | ---: | ---: |
| Guarded and affine CNF with ordinary controls | 2.1649 s | 105.9 ms | 140.7 ms | 328.0 ms |
| Guarded and affine native XOR | 44.2 ms | 42.3 ms | 42.6 ms | 181.2 ms |
| Oversized components CNF | 8.0238 s | 40.9 ms | 47.3 ms | 242.6 ms |
| Oversized components native XOR | 8.0300 s | 48.1 ms | 45.1 ms | 223.1 ms |

All 112 combined trials were independently verified. There were 432 verified answers across the four lanes, and the 16 timeouts were in the unsplit adaptive-auto control. Both ordinary CNF controls retained DRAT and the solver's default chronological backtracking. The combined selector also uses ordinary DRAT for clausal cycles that lack enough recovered higher-arity parity. The fixed configuration had a small native oversized-lane advantage. The one-core public confirmation data stay reserved.

All nine Release and ASan/UBSan targets passed. The four run directories are `results/adaptive-structured-pivot`, `results/adaptive-structured-pivot-native`, `results/adaptive-structured-split` and `results/adaptive-structured-split-native`.
