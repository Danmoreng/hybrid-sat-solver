# Adaptive proof format and backtracking results

The four adaptive profiles crossed hybrid versus automatic certification with disabled versus backend chronological backtracking. The proof checker dispatches from the file prefix and validates all formats against the original input. A new `bind` phase records hashing of the exact captured bytes or canonical structured CNF. Automatic binary DRAT skips hashing. The historical hybrid profile still behaves as before.

The measured candidate tree was `8e81770d4586c6745363e32fc8bb94bfc76d39fc`. Synthetic comparisons used logical CPU 3, four repetitions and a two-second cap. The pair of public development cases used 30 seconds per solver and 180 seconds per checker. Each variant for a public case ran on the same CPU.

| Adaptive certificate and search | Three ordinary CNFs PAR-2 | Full synthetic CNF PAR-2 | Native XOR PAR-2 |
| --- | ---: | ---: | ---: |
| Hybrid, chronological backtracking off | 144.9 ms | 195.3 ms | 31.1 ms |
| Hybrid, backend backtracking | 90.9 ms | 141.3 ms | 31.1 ms |
| Automatic, chronological backtracking off | 108.7 ms | 159.2 ms | 31.9 ms |
| Automatic, backend backtracking | 66.1 ms | 116.6 ms | 31.0 ms |

Automatic certification plus normal clausal search reduced ordinary-CNF PAR-2 by 54% and brought it within 0.8 ms of the plain nonadaptive candidate. It retained all 20 certified native trials and all 32 certified identical-CNF trials. On guarded mixed cases, the trail path forced the original stack-compatible backtracking in all four variants.

| Public development case | Hybrid and disabled | Hybrid and backend | Auto and disabled | Auto and backend | Plain candidate |
| --- | ---: | ---: | ---: | ---: | ---: |
| `scc` | 11.520 s | 7.630 s | 8.915 s | 5.785 s | 5.545 s |
| `ntil` | Timeout | 15.959 s | Timeout | 13.733 s | 13.606 s |

The `ntil` difference follows backtracking even with a fixed proof format. Both factors matter for `scc`. Its proof fell from 125.8 MiB to 50.5 MiB. Each public timing represents a single development trial. The synthetic comparisons had 244 verified cases and 16 timeouts in parity-disabled controls. The public comparisons produced eight verified answers and two timeouts. No proof or witness was rejected.

The tested improvement is available through `--policy=adaptive --proof-format=auto --cdcl-chrono=backend`. The automatic proof mode also keeps standard backtracking on plain CNF under the default compatibility setting. The plain standalone default and the frozen confirmation data stay as benchmark controls.

The local runs `results/adaptive-proof-cnf`, `results/adaptive-proof-native`, `results/adaptive-proof-scc` and `results/adaptive-proof-ntil` preserve all source hashes, commands, certificates, verification and phase timings.

All nine CTest targets passed under Release and ASan/UBSan. Targeted regressions check automatic DRAT, forced backtracking, scoped hybrid proofs and trail compatibility against the independent checker.
