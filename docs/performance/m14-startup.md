# M14 · Cold CLI startup and proof setup

Parent monotonic timestamps are taken at process launch. The CLI `--timing` records entry, option parsing, file open, proof close and flushed output, alongside the normal parse, hash binding, backend load, model extraction and solve timings.

| Frozen family representative | Cold solver (ms) | Launch to entry (ms) | Input (ms) | Backend load (ms) | Solve plus proof close (ms) | Proof close alone (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Pigeonhole 8, instrumented | 4.452 | 3.565 | 0.085 | 0.000 | 0.162 | 0.010 |
| Duplicate equivalence, instrumented | 45.813 | 3.549 | 11.157 | 19.858 | 6.631 | 0.004 |
| Random 4-CNF, instrumented | 145.332 | 3.519 | 0.195 | 0.348 | 140.203 | 0.008 |

The dominant block on the short cold cases was launch before entering the CLI. The Linux build option `SAT_DEFER_CRYPTO=ON` defers loading the exact shared OpenSSL dependency to the first SHA-256 input binding. On the ten predeclared short cases, the sum of solver medians was 43.99 ms deferred, 50.14 ms with eager linking from the same sources and 49.25 ms on the frozen release. The median launch-to-entry time was 2.961 ms deferred and 3.561 ms eager. On a cold affine proof the deferred library load shifted roughly 0.6 ms into binding. Both builds verified every answer, including the input-bound XOR proofs.

The 12.3% gain over eager linking and 10.7% over the frozen release fall below the 20% adoption threshold. The build option remains experimental and defaults to eager linking. The match used one fixed CPU 4, eleven repetitions, shuffled orders, 30 seconds per solver and 180 seconds for verification. The instrumentation schedules capped the solver at 9,900 and 11,880 core-seconds respectively. [Timing schedule](../../benchmarks/performance/m14-timing.json) · [Phase timings](m14-timing-phases.csv) · [Loader schedule](../../benchmarks/performance/m14-loader.json) · [Loader trial rows](m14-loader-trials.csv)

```sh
cmake --build --preset release --parallel 4
cmake -S . -B build/performance/m14-deferred -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DSAT_DEFER_CRYPTO=ON
cmake --build build/performance/m14-deferred --parallel 4
cp benchmarks/performance/m14-loader.json results/m12/analogue/performance-m14-loader.json
python3 tools/bench/performance.py run results/m12/analogue/performance-m14-loader.json \
  results/performance-m14-loader --baseline build/performance/base/hybrid-sat \
  --candidate build/performance/m14-deferred/hybrid-sat --ablation eager build/release/hybrid-sat --cpu 4
```
