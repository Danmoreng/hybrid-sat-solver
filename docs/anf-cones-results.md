# Verified nonlinear cone comparison

All six native profiles verified all 27 runs each on the nine fresh cases. Each of the four pinned Bosphorus profiles provided 15 verified SAT models and 12 agreeing UNSAT answers in the uncertified lane. There were no timeouts. The comparison used three runs per case on CPU 3, two seconds per solver and a 540 solver core-second ceiling. The measured source tree was `be326a93b3d741c56d67d0749f48a92efbc743a4`.

| Selected case | Flat ANF (ms) | Native graded (ms) | Native lexicographic (ms) | Bosphorus F4 (ms) | Bosphorus F5 (ms) | Bosphorus BRiAl (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4-bit input-first, UNSAT | 7.23 | 8.46 | 8.41 | 15.26* | 15.22* | 42.33* |
| 4-bit output-first, UNSAT | 7.42 | 8.39 | 7.87 | 14.16* | 14.18* | 40.35* |
| 5-bit input-first, UNSAT | 12.69 | 13.06 | 13.07 | 71.79* | 71.54* | 169.52* |
| 3×3 product 11, UNSAT | 6.90 | 7.15 | 7.16 | 11.03* | 11.02* | 11.13* |
| Affine control | 6.94 | 7.33 | 7.43 | 12.91 | 12.86 | 12.80 |

Values show median solver time including source conversion. An asterisk marks an uncertified reference answer. The median certified suite solve-time sum was 69.37 ms for flat ANF and 72.33–75.74 ms with the optional native reductions. On the four-bit contradiction, output-first numbering reduced the lexicographic trace from 128 multiplication steps to 26. The graded path used 128 for both orders. Flat ANF was still faster than both reductions including verification. The five-bit relation exceeded the native support limit, and the arithmetic cone exceeded the allowed source degree. Both proceeded through the complete encoding.

F4 and F5 were close on this schedule. Each was faster than the external lexicographic and BRiAl modes on the bijections. Flat ANF closed every case without invoking a Gröbner method. These measured cones show no reason to build a new native F4 or F5 kernel. The results apply to small substitution and arithmetic relations with explicit Boolean semantics.

```sh
cmake --build --preset release
python3 tools/bench/anf_run.py --experiment cones --cpu 3 \
  --repetitions 3 --core-seconds 540 --output results/anf-cones
```
