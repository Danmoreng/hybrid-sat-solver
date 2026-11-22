# M9 decomposition results

The component graph includes every CNF clause, native XOR equation and assumption. ANF and cardinality inputs enter it after complete Boolean encoding. Variable-disjoint pieces use SCC-based 2-SAT, Horn forward propagation or affine elimination where applicable. The symbolic profile tries an ordered BDD on small mixed pieces with shared work and size limits. A complete solver handles other pieces and certifies contradictions from affine and BDD pieces. The independent checker binds each nested proof to the original file, assumption scope, row indices and injective variable map.

Release and ASan/UBSan passed eight CTest targets. The decomposition target checked 64 component systems exhaustively, an entangled CNF/XOR system and mutations to certificate scope and provenance. The benchmarked source tree was `dba559cb03b4f93ac2b1070609101b71710aac41`. The suites ran one thread pinned to CPU 3, with four repetitions and a two-second solver timeout. All 228 trials were independently verified.

| Workload | Monolithic XOR root | Exact components | Symbolic components |
| --- | ---: | ---: | ---: |
| Identical CNF suite median PAR-2 | 82.1 ms | 162.6 ms | 155.3 ms |
| Native XOR suite median PAR-2 | 40.5 ms | 19.5 ms | 19.6 ms |
| Native affine SAT median | 25.192 ms | 6.550 ms | 6.582 ms |
| Native affine UNSAT median | 9.695 ms | 7.208 ms | 7.229 ms |
| Small mixed CNF pieces median | 6.305 ms | 13.900 ms | 6.534 ms |

Kissat led the identical CNF suite at 76.6 ms PAR-2. CryptoMiniSat took 85.0 ms on the native XOR suite. Specialized 2-SAT and Horn lanes improved on the monolithic candidate. The clausal affine cases incurred extra component and certificate work, and the native entangled control favored CryptoMiniSat. Keep decomposition opt-in and use the native affine evidence for M10. Raw rows, certificates and checker timings are in local `results/m9-components` and `results/m9-components-native`.
