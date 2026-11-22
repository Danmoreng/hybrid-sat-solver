# Bounded initial local search results

The default backend and both initial DDFW profiles verified all 32 runs each. Disabling walks verified 24 of 32 and timed out four times on each of the 900- and 1,200-variable SAT cases. The comparison used seed zero in the solver, four repetitions on CPU 3, a two-second solver cap and 256 solver core-seconds. All UNSAT answers used checked DRAT certificates. The measured tree was `aa993d5b4f53c693071cc30b2be316884ae704b8`.

| Case | Backend solve (ms) | 25k-tick initial solve (ms) | 250k-tick initial solve (ms) | Backend with check (ms) | 25k-tick initial with check (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Planted 180, SAT | 34.98 | 4.83 | 4.86 | 88.54 | 58.48 |
| Planted 420 A, SAT | 382.84 | 6.26 | 6.26 | 439.09 | 62.85 |
| Planted 420 B, SAT | 674.82 | 6.34 | 6.29 | 731.42 | 62.88 |
| Planted 900, SAT | 1,023.22 | 8.49 | 8.56 | 1,084.71 | 69.68 |
| Planted 1,200, SAT | 1,327.10 | 13.00 | 12.49 | 1,392.36 | 78.44 |
| Pigeonhole 7, UNSAT | 48.50 | 52.03 | 58.75 | 140.94 | 146.39 |
| Pigeonhole 8, UNSAT | 483.13 | 486.37 | 494.03 | 857.36 | 889.82 |
| Root contradiction | 4.03 | 4.11 | 4.06 | 73.50 | 73.79 |

The 25,000-tick profile lowered the measured CDCL conflict count to zero on all five planted cases. The ordinary backend used 2,556 to 28,014 conflicts on them. Both initial budgets solved all five quickly. The smaller budget had less overhead on the two pigeonhole controls and is the setting for follow-up selection. An initial round has no authority to return an uncertified negative result. The same CDCL solver remains available to continue search and all final answers pass the original checker.

The improvement gate was met across this planted family. The raw configurations stay explicit while a separate run tests input-based gating on fresh cases. Release and sanitizer correctness checks included both SAT and UNSAT for all four settings.

```sh
cmake --build --preset release
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite local-search --config local-search --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 256 --output results/local-search
```
