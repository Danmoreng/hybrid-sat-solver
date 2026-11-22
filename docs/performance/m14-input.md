# M14 · Buffered input snapshots

`--cnf-io=buffered` reads the existing proof-bound DIMACS snapshot in blocks and parses directly from its exact byte sequence. The legacy stream and block parser share the DIMACS grammar. The same captured bytes are hashed when the selected proof format binds an input. Plain streaming calls keep their established path.

All 495 trials on CPU 4 were independently verified. The locked comparison used eleven repeats at 30 seconds per solver and a maximum of 14,850 solver core-seconds. The table shows medians in milliseconds.

| Case | Legacy parse | Buffered parse | Frozen cold solver | Legacy cold solver | Buffered cold solver |
| --- | ---: | ---: | ---: | ---: | ---: |
| Duplicate equivalence | 11.525 | 7.363 | 45.571 | 46.126 | 42.411 |
| Four-round planted query | 2.035 | 1.378 | 12.511 | 12.637 | 12.063 |
| Dense affine SAT | 0.842 | 0.643 | 9.002 | 9.128 | 8.961 |
| Pigeonhole 8 | 0.092 | 0.093 | 4.388 | 4.389 | 4.432 |

The sum of medians on the larger controls was 217.80 ms buffered, 222.34 ms legacy and 221.09 ms frozen. On the ten short cases it was 50.28, 50.24 and 49.23 ms, respectively. Buffering stays optional given the short-case result. The parser checks cover malformed inputs, a line spanning more than two blocks, CRLF, a wrapped final clause without a terminating newline and independent checking against the exact bytes.

[Locked schedule](../../benchmarks/performance/m14-input.json) · [Trial rows](m14-input-trials.csv)

```sh
cp benchmarks/performance/m14-input.json results/m12/analogue/performance-m14-input.json
python3 tools/bench/performance.py run results/m12/analogue/performance-m14-input.json \
  results/performance-m14-input --baseline build/performance/base/hybrid-sat --cpu 4
```
