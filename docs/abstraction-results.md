# Bounded abstraction and refinement results

All 120 runs verified in the comparison with flat solving, symbolic components and bounded refinement. Each case ran four times on CPU 3 with a two-second solver cap. The CNF and native schedules reserved 216 and 24 solver core-seconds. The measured source tree was `dd41a4360bbf8824ee433f2d9be74d1ab91e11c5`.

| Case | Flat solve (ms) | Symbolic solve (ms) | Refine solve (ms) | Flat with check (ms) | Symbolic with check (ms) | Refine with check (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Connected PHP6 core | 59.50 | 94.72 | 27.27 | 401.97 | 434.57 | 203.38 |
| Disjoint PHP6 core | 47.01 | 35.93 | 26.62 | 346.04 | 205.56 | 196.30 |
| Disjoint PHP7 core | 165.38 | 97.40 | 217.58 | 476.27 | 285.68 | 529.38 |
| Valid first witness | 35.08 | 79.38 | 19.05 | 188.25 | 233.36 | 172.38 |
| One refinement, SAT | 19.69 | 40.38 | 11.71 | 118.33 | 138.82 | 110.35 |
| One refinement, UNSAT | 15.55 | 16.08 | 11.41 | 181.57 | 124.80 | 119.84 |
| Refinement cap, SAT | 11.20 | 15.11 | 14.20 | 80.59 | 84.89 | 83.46 |
| Native narrow XOR contradiction | 18.91 | 15.92 | 11.55 | 189.17 | 124.54 | 121.50 |
| Ordinary no-probe control | 6.23 | 6.53 | 6.30 | 59.17 | 59.39 | 59.23 |

The connected PHP6 core cleared the target against both controls. It used 133 source rows from a query with 18,133 clauses. PHP7 exhausted the 6,000-conflict allowance for an individual speculative solve and paid for a full fallback. The SAT fallback control added 384 original rows across three refinements and returned a complete-backend witness after the fourth probe. The source checker used the same exact row and variable mapping for every UNSAT subset and verified SAT against all original rows. A scoped test also rejected an invalid row index and a changed scope.

The profile remains explicit. It caps each query at 32,768 variables, 40,000 rows and 600,000 flat clause entries. The first relaxation includes ordinary clauses of width at most eight, all explicit XORs and the scoped units. Up to four probes each take at most 6,000 CDCL conflicts. The pilot exposed both worthwhile source selection and duplicate search on a slightly harder core.

```sh
cmake --build --preset release
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite abstraction --config abstraction --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 216 --output results/abstraction-complete
python3 tools/bench/run.py --suite abstraction-native --config abstraction --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 24 --output results/abstraction-native-complete
```
