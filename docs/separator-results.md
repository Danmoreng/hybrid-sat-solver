# Certified conditioning on one separator

The conditioned profile verified all 32 CNF runs. Flat maintained XOR and symbolic components each verified 28 of 32. All three profiles verified their eight native-source runs. The remaining eight total solver runs timed out, all on the 84-vertex guarded contradiction. Four repetitions used CPU 3 and a two-second solver cap. The CNF and native schedules reserved 192 and 48 solver core-seconds. The measured tree was `847963e75f27c26643fdee35b0eaf24e1eacb5d6`.

| Selected case | Flat solve (ms) | Symbolic solve (ms) | Conditioned solve (ms) | Symbolic with check (ms) | Conditioned with check (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Guarded 48, SAT on early branch | 6.00 | 6.29 | 7.05 | 58.97 | 60.36 |
| Guarded 48, SAT on late branch | 5.97 | 6.21 | 7.56 | 58.95 | 60.95 |
| Guarded 48, UNSAT | 502.13 | 503.19 | 7.44 | 707.42 | 74.97 |
| Guarded 84, UNSAT | 4 timeouts | 4 timeouts | 8.50 | — | 78.68 |
| Connected pigeonhole control | 74.98 | 75.29 | 75.50 | 154.40 | 154.52 |
| Disjoint Horn control | 7.17 | 6.42 | 6.24 | 62.11 | 61.27 |
| Affine interface, CNF, UNSAT | 6.23 | 6.55 | 8.75 | 70.79 | 82.29 |
| Affine interface, native, UNSAT | 6.12 | 6.52 | 6.77 | 72.68 | 73.10 |

On the 48-vertex guarded contradiction, the proof fell from 3,111,565 bytes to 1,999 bytes and total time fell by about 89%. The candidate tried one branch on early SAT and both branches on late SAT and UNSAT. It bypassed the prepass on the already disconnected control. The native affine interface was tied in incidence with its other variables and fell outside the eight candidates. Existing native reasoning already solved it quickly. The losses on SAT and clausal affine controls support keeping the profile explicit while testing broader selectors.

The candidate scans at most 24,000 variables, 20,000 source rows and 120,000 literal occurrences, and conditions at most one free variable per query. The checker reconstructs both residuals from original CNF/XOR rows and the exact scope before checking each leaf. The tests exercised a signed-XOR contradiction under an assumption, a witness on the second branch, and malformed coverage, body length, extra data and scope. Both build presets ran the complete test suite.

```sh
cmake --build --preset release
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite separator --config separator --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 192 --output results/separator
python3 tools/bench/run.py --suite separator-native --config separator --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 48 --output results/separator-native
```
