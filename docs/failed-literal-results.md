# Failed-literal probing results

All 60 runs verified across five inputs, three probing settings and four repetitions on CPU 3. Each solver had a two-second cap and the schedule reserved 120 solver core-seconds. The measured tree was `71f5c651ab2337a162ec2efbd1cf2df4d8b97518`.

| Case | Default solve (ms) | Disabled solve (ms) | More probing (ms) | Default with check (ms) | Disabled with check (ms) | More with check (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hidden units, large SAT | 18.76 | 18.77 | 18.79 | 123.62 | 123.07 | 123.65 |
| Hidden units, large UNSAT | 43.69 | 43.63 | 43.76 | 127.75 | 127.22 | 127.46 |
| Hidden units, small UNSAT | 4.41 | 4.39 | 4.42 | 74.72 | 75.07 | 74.72 |
| Pigeonhole 8 | 480.76 | 364.30 | 372.98 | 854.74 | 662.65 | 684.39 |
| Planted SAT | 601.27 | 602.06 | 600.94 | 655.65 | 656.46 | 655.14 |

The hidden-unit family emitted identical proof sizes across all settings and showed no measurable speed advantage. On pigeonhole, both changes reduced the proof and sped up the verified result. They changed the search path in different ways, so that single control gives no general direction for changing the schedule. The main solver continues using the backend's ordinary probing policy.

```sh
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite failed-literal --config failed-literal --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 120 --output results/failed-literal
```
