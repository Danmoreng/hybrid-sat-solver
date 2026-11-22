# Oversized XOR root splitting results

`--xor-split=root` forms overlapping, bounded root blocks from individually oversized connected components. It extracts only contradictions and units from those auxiliary blocks. The ordinary root and trail paths keep their full-component semantics and the backend receives every original constraint. A row wider than the packed limit remains represented by the complete encoding.

The measured tree was `c833037b450d5cd28480bf4827405a08fe26d87a`. Both six-case lanes used one CPU, four repeats and two seconds per solver process. All 96 split trials were independently verified. The older root and pivot profiles had 32 timeouts in total, and all other trials verified.

| End-to-end regime | Root with splitting off | Root with splitting on | CryptoMiniSat parity |
| --- | ---: | ---: | ---: |
| Identical CNF median PAR-2 | 8.0292 s | 47.4 ms | 239.5 ms |
| Native XOR median PAR-2 | 8.0276 s | 45.0 ms | 223.3 ms |

The two attached Tseitin contradictions timed out in every unsplit run. With splitting they took 6.71 and 9.50 ms on identical CNF, and 6.50 and 8.74 ms on native inputs. The proofs name only original equations, including the originating parity clauses when the input is CNF. On the 603-row cycle the contradiction spans blocks, and the complete backend still certifies it. The SAT attachments and cross-block controls incurred less than 1 ms additional median solver time per case.

The target gate passed. The option is useful for local contradictions inside a larger connected component. Exact commands, phase data and certificates are in local `results/xor-split-cnf` and `results/xor-split-native`. To run the screens on new directories, use `tools/bench/run.py --suite xor-split --config xor-split` and the corresponding `xor-split-native` combination with four repetitions, an available CPU and a 240-core-second budget per lane.

All nine Release and ASan/UBSan targets passed. The block oracle checked row coverage, overlap and both packed limits. The certificate tests checked split-derived contradictions against original CNF and native XOR bytes and verified the model for the deliberately skipped 257-variable row.
