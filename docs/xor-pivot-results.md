# Incremental pivot results

`--xor=pivot` maintains a reduced GF(2) basis. Removing a free column updates its affected rows. Removing a pivot column introduces at most one replacement pivot. Each update records the affected row slots and can be reversed exactly. Row provenance is carried through addition and undo. The complete clausal encoding remains loaded when the propagator reaches its work limit.

The measured tree was `93614b56e6b96c17a820b597f031932234c2bce3`. Both lanes used one logical CPU, four repetitions and a two-second solver limit. The five CNF profiles verified every trial. The native root profile reached the limit eight times. All 64 pivot trials and 284 of 292 overall trials were independently verified.

| Benchmark | Trail projection | Incremental pivots | CryptoMiniSat parity |
| --- | ---: | ---: | ---: |
| Mixed identical CNF median PAR-2 | 2.1081 s | 0.0401 s | 0.1428 s |
| Full identical CNF median PAR-2 | 2.2087 s | 0.1400 s | 0.3279 s |
| Full native XOR median PAR-2 | 0.0460 s | 0.0423 s | 0.1829 s |
| 72-vertex guarded CNF median | 1,021.021 ms | 6.311 ms | 34.424 ms |
| 82-vertex guarded CNF median | 953.709 ms | 15.156 ms | 36.191 ms |

On the 72-vertex case, the reference made 1,001 reductions before reaching its search algebra budget. The new mode used one initial reduce plus 155 assignments and 150 undo operations. The proof shrank from 10,003,080 to 6,214 bytes. It also finished before a large CDCL fallback. Both ordinary CNF controls stayed within tolerance. Small SATs can still favor a baseline with lower overhead.

The mixed-CNF gate passes. Keep the pivot mode available as a verified specialized configuration. The next experiments can measure sparse indexing, oversized components and binary certificates against it. The local `results/xor-pivot-cnf` and `results/xor-pivot-native` contain the exact runs and checker outputs.

All nine Release and ASan/UBSan targets passed. The kernel compared 2,234 projection states with fresh Gaussian reduction over ten column counts and reconstructed every checked row from source provenance. The trail test added the pivot mode to 1,200 scoped incremental queries against an exhaustive oracle and the original solver. Original-input certifier tests include pivot propagations and undo.
