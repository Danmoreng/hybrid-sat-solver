# Weighted rounded pseudo-Boolean cuts

Both candidate profiles verified all 24 runs, with six source cases and four repetitions on CPU 3. The solver cap was 2 s per run, with 144 core-seconds reserved for all 72 candidate and reference runs. No solver or verifier timed out. Bitwuzla verified all 12 SAT witnesses and returned 12 UNSAT results without a checked proof. The measurement tree was `341f4370da0f0c29aaf703b58e98a521be201a81`.

| Case | Slack solve (ms) | Cuts solve (ms) | Slack solve plus check (ms) | Cuts solve plus check (ms) |
| --- | ---: | ---: | ---: | ---: |
| Scaled 8, UNSAT | 10.34 | 5.31 | 256.64 | 212.55 |
| Scaled 35, UNSAT | 74.78 | 5.46 | 736.98 | 213.49 |
| Scaled 64, UNSAT | 79.59 | 5.44 | 1,075.41 | 213.69 |
| Scaled 8, SAT | 6.00 | 5.99 | 70.21 | 70.17 |
| Scaled 35, SAT | 115.18 | 116.33 | 180.64 | 181.13 |
| Signed overflow, SAT | 5.31 | 5.36 | 69.27 | 69.78 |

Values are medians over four repetitions and include the source conversion. The median certified PAR-2 sum across the six cases fell from 291.39 to 143.87 ms. Each UNSAT cut reduced the emitted solver query to a single empty clause. The largest SAT control tried 105 row pairs and emitted the same number of clauses as slack. The overflow control skipped one orientation and preserved the independently checked assignment.

The scaled contradiction family clears the predeclared 10% target with verification included. The controls show up to roughly 1% solver overhead on this suite. The bounded rule remains an explicit profile pending broader weighted data. The independent v3 trace records one original inequality pair and replays ceiling division, orientation, combination and the scoped upper bound. This measured configuration still checks the clausal proof and source bridge and reports their time. General search-time cut learning and VeriPB interoperability remain open.

```sh
cmake --build --preset release
python3 tools/bench/cardinality_run.py --experiment cuts --cpu 3 \
  --repetitions 4 --core-seconds 144 --output results/pb-cuts
```
