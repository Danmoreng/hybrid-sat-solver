# Bounded frontier dynamic programming results

All 132 runs verified. The one-core comparison used four repetitions on CPU 3 and a two-second solver cap. The CNF and native schedules had ceilings of 144 and 120 solver core-seconds. The measured tree was `e56a30f191c7739527f69e2ccb3e1783fe8acd50`.

| Selected case | Flat solve (ms) | Symbolic solve (ms) | Frontier solve (ms) | Symbolic with check (ms) | Frontier with check (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 96 stages, SAT | 7.54 | 8.15 | 6.41 | 62.71 | 61.19 |
| 96 stages, UNSAT | 7.38 | 8.07 | 6.77 | 76.37 | 82.72 |
| 640 stages, SAT | 18.48 | 21.95 | 11.82 | 95.04 | 84.53 |
| 640 stages, UNSAT | 17.54 | 20.93 | 13.80 | 129.67 | 177.32 |
| 640 stages, native SAT | 17.63 | 20.92 | 11.23 | 94.86 | 84.75 |
| 640 stages, native UNSAT | 16.59 | 19.91 | 13.06 | 137.60 | 168.71 |
| 96 stages, bit-plane order, UNSAT | 7.29 | 7.92 | 8.11 | 76.18 | 76.42 |
| Connected pigeonhole control | 75.08 | 75.28 | 75.28 | 154.40 | 154.53 |

The time-step order used at most three live bits, with 15,357 allocated slots in the 640-stage SAT case. The candidate cleared the 10% target against symbolic on both large SAT cases. The matching UNSAT proofs were smaller, but the independently recomputed Boolean tables outweighed the solver savings. The bit-plane order and pigeonhole control reached the width limit and used the complete backend. They incurred less than 0.3 ms in median solver time over symbolic. The profile remains opt-in.

The forward solver bounds its local components at 8,192 variables, 50,000 rows, twelve retained bits and a shared work allowance of two million units. For a frontier UNSAT result, the compact rows are bound to the source with an existing component proof. A distinct reverse-order checker combines exact Boolean tables and rejects when its own size or work budget is exceeded. Exhaustive small CNF/XOR tests, signed repeated terms, scoped model lifting and proof mutation passed in both presets.

```sh
cmake --build --preset release
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite frontier --config frontier --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 144 --output results/frontier
python3 tools/bench/run.py --suite frontier-native --config frontier --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 120 --output results/frontier-native
```
