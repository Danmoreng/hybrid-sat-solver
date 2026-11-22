# Shape-gated initial walk results

All 84 runs verified, using three profiles, seven fresh cases, four repetitions on CPU 3 and a two-second solver cap. The schedule reserved 168 solver core-seconds. The measured tree was `56b06646a429eb34508ddd34b0e5fa42c7c9f298`.

| Case | Backend solve (ms) | Adaptive solve (ms) | Backend with check (ms) | Adaptive with check (ms) | Gate opened |
| --- | ---: | ---: | ---: | ---: | --- |
| Planted 266 A | 25.79 | 5.25 | 80.39 | 59.77 | Yes |
| Planted 266 B | 123.02 | 5.45 | 177.53 | 60.27 | Yes |
| Planted 550 | 162.89 | 6.81 | 220.54 | 64.63 | Yes |
| Eligible padded 3-CNF, UNSAT | 415.03 | 385.93 | 721.75 | 682.24 | Yes |
| Mixed width | 5.69 | 5.68 | 59.33 | 59.22 | No |
| Pigeonhole 7 | 48.20 | 48.15 | 140.34 | 140.33 | No |
| Small planted | 4.33 | 4.34 | 56.77 | 56.91 | No |

The three freshly seeded eligible SAT inputs cleared the improvement gate and used zero CDCL conflicts under both the forced and adaptive initial walk. The eligible UNSAT input remained certified, with a small improvement on this seed. The gate avoided the roughly 6-ms verified penalty of forcing the walk on pigeonhole. The forced walk was about 0.9 ms faster on the excluded mixed instance. The shape rule is deterministic and based only on the source passed to CDCL. The results support keeping it available as `--local-search=adaptive` and evaluating it on a broader frozen set.

```sh
cmake --build --preset release
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite local-search-gate --config local-search-gate --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 168 --output results/local-search-gate
``
