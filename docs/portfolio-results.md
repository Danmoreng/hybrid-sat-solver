# Certified process portfolio results

The mixed pair verified all 28 runs. Each homogeneous pair verified 24 of 28. The corresponding one-core profiles produced the same solve counts as their solver families. All 16 trial timeouts were on the guarded XOR contradiction, and independently certified outputs had no rejections. The race tracked 76 canceled workers and 24 timed-out workers. The measured tree was `75c586c4439e882c40a0266bf3075955909d6ac4`.

| Two-core profile | Verified | Median verified score (s) | Median CPU work per suite (s) | Median summed RSS upper bound (MiB) |
| --- | ---: | ---: | ---: | ---: |
| CaDiCaL seeds 0 and 1 | 24/28 | 5.534 | 5.438 | 51.45 |
| Kissat seeds 0 and 1 | 24/28 | 4.973 | 4.689 | 51.45 |
| Structured candidate and Kissat | 28/28 | 1.072 | 0.541 | 51.47 |

The score sums solve plus check time for valid answers and four seconds per timeout. Each suite repetition used the same seven inputs. CPU work sums solver workers through cleanup. The per-trial RSS figure is an upper bound obtained by summing the two individual peaks. The mixed candidate won 16 of 28 races and Kissat won 12. The current structured candidate used the deterministic initial-walk gate.

| Selected case | One-core candidate (ms) | One-core CaDiCaL (ms) | One-core Kissat (ms) | Two-core mixed (ms) |
| --- | ---: | ---: | ---: | ---: |
| Guarded XOR, UNSAT | 83.66 | 4 timeouts | 4 timeouts | 83.97 |
| Planted 550, SAT | 66.77 | 221.98 | 145.39 | 68.84 |
| Connected PHP6 core | 235.02 | 165.05 | 192.66 | 230.90 |
| Pigeonhole 8 | 921.45 | 858.88 | 277.33 | 297.41 |

These times include verification. The mixed pair improved solve coverage at the same two-core allocation. It did not improve coverage over the single candidate on this suite. Its verified suite score fell from 1.789 s for the one-core candidate to 1.072 s by using Kissat on part of the workload. Keep the one- and two-core comparisons separate. Workers share the input bytes, but no learned clauses. The first complete solver answer is selected, the other process group is stopped, and the selected artifact is independently checked before accepting the result.

All workers ran at the two-second cap with 2 GiB each. The two-core allocations used CPUs 3 and 4 on distinct physical cores, alternating lane placement across four repetitions. The 168 trials reserved 504 solver core-seconds. The run folder includes raw wait4 logs, winner and cancellation details, proof hashes and separately timed checkers.

```sh
cmake --build --preset release
python3 tools/bench/portfolio_run.py --cpus 3 4 --repetitions 4 \
  --core-seconds 504 --output results/portfolio
```
