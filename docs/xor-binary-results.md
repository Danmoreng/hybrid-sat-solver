# Binary XLRUP results

The binary profile emits the same original XOR, recovered XOR, explanation and ordered RUP records as the text profile. The hybrid wrapper still binds the exact source bytes and ordered assumptions. The wrapper version selects the pinned checker codec. With `--proof-format=auto-binary`, ordinary eligible CNFs use DRAT and hybrid certificates use binary XLRUP.

The measured tree was `32c8b7fece78867d379c88ab4d750711e772e7ee`. The guarded CNF and native comparisons used four repeats on CPU 3 with a two-second solver limit. Both `scc` trials used CPU 4, a 30-second solver limit and a separate 180-second checker limit.

| Comparison | Text UNSAT proofs | Binary UNSAT proofs | Text / binary validated PAR-2 |
| --- | ---: | ---: | ---: |
| Identical CNF trail | 84.92 MiB | 39.75 MiB | 2.2001 / 2.0416 s |
| Identical CNF pivot | 3.68 MiB | 1.57 MiB | 140.1 / 132.8 ms |
| Native XOR pivot | 0.046 MiB | 0.021 MiB | 42.6 / 42.7 ms |
| Public development `scc` hybrid | 125.82 MiB | 56.58 MiB | 11.155 / 10.490 s |

The `scc` check took 21.36 s with text and 18.36 s with binary. The single pair isolates proof encoding under fixed adaptive settings. The larger trail profiles also used up to 365.7 MiB peak checker RSS with text and 134.7 MiB with binary. All 258 trials across the three lanes were independently verified. The binary option passes the size gate, improves the larger certified CNF screens, and stays close to neutral on small native runs. Exact commands, certificate formats and raw timings are in local `results/xor-binary-cnf`, `results/xor-binary-native` and `results/xor-binary-scc`.

All nine Release and ASan/UBSan targets passed. Targeted regressions also covered version mismatch, deleted proof steps, scope mismatch, ordinary DRAT with auto-binary and binary nested component proofs.
