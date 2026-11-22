# Component model cache results

All 84 runs were independently verified. Each profile ran four repetitions on CPU 3 with a two-second solver cap. The plain and native schedules reserved 144 and 24 solver core-seconds. The measured tree was `7ea52d5a2ad298557a74dec39180958f41320baf`.

| Case | Flat solve (ms) | Symbolic solve (ms) | Cached solve (ms) | Symbolic with check (ms) | Cached with check (ms) | Hits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Repeated mixed | 23.16 | 64.68 | 15.90 | 156.57 | 107.68 | 399 |
| Repeated mixed, native XOR | 17.14 | 36.53 | 10.57 | 108.31 | 82.43 | 179 |
| Repeated Horn | 7.91 | 6.55 | 6.71 | 63.36 | 63.35 | 179 |
| Reordered mixed | 15.22 | 34.24 | 35.41 | 104.06 | 105.78 | 0 |
| Distinct mixed | 16.84 | 34.25 | 35.49 | 103.82 | 105.04 | 0 |
| Repeated with an altered UNSAT piece | 7.93 | 14.40 | 7.27 | 81.71 | 74.62 | 58 |

The startup-inclusive time with verification improved by 31% and 24% on the repeated mixed controls compared with ordinary symbolic components. Cached symbolic also beat flat solving by about 31% and 38% before checking on those two cases. Identical clauses in different orders missed the exact key on all 180 pieces. This conservative signature charges about 1 ms extra against symbolic on the two misses-only controls. The altered piece used its own UNSAT proof and independently checked row mapping.

The cache is limited to queries with several components. Admissible components use 2–128 local variables and at most 4,096 literal and row-boundary entries. It has 512 entries and an eight-MiB key-and-model payload budget. It stores only SAT models checked on their exact local rows and scoped units. The release and ASan/UBSan tests also verify cache hits under renaming and an independently certified contradiction after changing the assumption scope. The profile stays explicit pending evidence that repeated components occur frequently in the target data.

```sh
cmake --build --preset release
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite component-cache --config component-cache --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 144 --output results/component-cache
python3 tools/bench/run.py --suite component-cache-native --config component-cache --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 24 --output results/component-cache-native
```
