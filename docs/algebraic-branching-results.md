# Parity-aware decision results

All 112 candidate runs verified. Four repetitions ran on CPU 3 with a two-second solver cap and 128 and 96 solver core-seconds for the clausal and native schedules. Both profiles used maintained XOR and binary XLRUP. The measured source tree was `b806419a8369429851c5c56101079eae7d9a2fb9`.

| Selected case | CDCL solve (ms) | Parity decisions (ms) | CDCL with check (ms) | Parity with check (ms) | Suggested decisions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Guarded 112, CNF UNSAT | 14.28 | 7.13 | 81.91 | 71.58 | 32 |
| Guarded 136, CNF UNSAT | 6.88 | 7.38 | 71.95 | 72.62 | 32 |
| Guarded 110, CNF SAT | 6.52 | 6.97 | 59.40 | 59.71 | 32 |
| Guarded 112, native UNSAT | 6.51 | 6.87 | 71.72 | 72.15 | 32 |
| Mixed, native SAT | 8.15 | 6.25 | 60.68 | 58.82 | 8 |
| Affine, CNF UNSAT | 6.13 | 6.16 | 69.86 | 70.01 | 0 |
| Ordinary pigeonhole | 75.13 | 75.09 | 154.31 | 154.58 | 0 |

The 112-vertex clausal contradiction passed the 10% target. It reduced parity-propagator backtrack notifications from 571 to 24. The native mixed witness used 336 scored row scans and reduced notifications from 160 to four. The same rule slowed several other cases. It remains explicit for further experiments. The ordinary and root-certified controls made no suggestions.

The decision heuristic inspects at most 512 source matrix rows, saves at most 64 rows with widths 2–12, and scores at most 128 callbacks and 32 affirmative suggestions. It contributes decisions only. The witness or proof is independently checked by the existing pipeline. Release and sanitizer tests also exercised observed assignments, undo, and exhaustion of the suggestion allowance.

```sh
cmake --build --preset release
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite algebraic-branching --config algebraic-branching --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 128 --output results/algebraic-branching-final
python3 tools/bench/run.py --suite algebraic-branching-native --config algebraic-branching --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 96 --output results/algebraic-branching-native-final
```
