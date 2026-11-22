# Sparse and dense pivot lookup results

The forced index visits the affected row bits directly and maintains a transposed column incidence as row additions change the basis. Automatic lookup rebuilds or drops the index at bounded density checks. Undo records remain valid across representation transitions. Every original proof and model is checked through the usual independent path.

The frozen tree was `44b2f2ba2fc436c469d1258b3b036fa55ccdd9de`. The kernel ran on CPU 3 with five 220 ms fresh-state batches per matrix and method, rotating order. It measures assignment and undo separately from initialization and verifies exact restoration after each sequence.

| Matrix | Scan per update | Indexed per update | Adaptive per update | Scan / indexed initialization |
| --- | ---: | ---: | ---: | ---: |
| Sparse 64 × 128 | 42.94 ns | 22.01 ns | 32.10 ns | 5.18 / 5.82 μs |
| Medium 64 × 128 | 132.80 ns | 70.81 ns | 116.67 ns | 5.20 / 6.47 μs |
| Dense 96 × 192 | 274.82 ns | 121.60 ns | 215.75 ns | 9.97 / 17.18 μs |

The index reduced per-update costs by 47–56% on these fixed streams. Dense inputs can become sparse while projected. Index setup added work on every matrix, most visibly on the dense fixture. The synthetic kernel excludes callback and certificate handling.

| End-to-end regime | Pivot scan median PAR-2 | Forced index | Adaptive index |
| --- | ---: | ---: | ---: |
| Nine identical CNF cases | 140.0 ms | 140.2 ms | 140.6 ms |
| Seven native XOR cases | 42.1 ms | 42.1 ms | 42.2 ms |

All 256 end-to-end trials were independently verified. The adaptive path built an index in all 56 adaptive structured runs and recorded 28 drops. All three pivot profiles emitted byte-identical UNSAT proofs per input. All nine Release and ASan/UBSan tests passed, including lookup reconstruction across density transitions. The kernel passes its measured gate. The end-to-end timings are effectively flat, so keep the packed scan as the usual pivot route and retain `pivot-sparse` and `pivot-auto` for explicit experiments on longer update streams.

```sh
g++ -std=c++20 -O3 -DNDEBUG -Isrc tools/bench/pivot_lookup.cpp build/release/libxor_kernel.a -o build/pivot-lookup
timeout 20s taskset -c 3 build/pivot-lookup
python3 tools/bench/run.py --suite pivot --config pivot-index --cpu 3 --repetitions 4 --core-seconds 288 --output results/xor-index-cnf
python3 tools/bench/run.py --suite pivot-native --config pivot-index-native --cpu 3 --repetitions 4 --core-seconds 224 --output results/xor-index-native
```

Local `results/xor-index-kernel`, `results/xor-index-cnf` and `results/xor-index-native` preserve the raw data.
