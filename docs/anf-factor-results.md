# Verified disjoint affine ANF factors

Factorization verified all 36 runs at a two-second cap. Each of flat ANF, ElimLin and degree-three XL verified 28 of 36. All four profiles used the same maintained XOR backend and legacy XLRUP output. There were nine development inputs, four repetitions, one logical CPU and a 288 solver core-second ceiling. The measured source tree was `73afb9263d5f9e82c71a59d90397286f68457df3`.

| Case | Flat solve (ms) | Factor solve (ms) | Flat solve plus check (ms) | Factor solve plus check (ms) |
| --- | ---: | ---: | ---: | ---: |
| Rectangular 6, SAT | 6.84 | 6.67 | 71.46 | 71.46 |
| Rectangular 6, UNSAT | 11.73 | 6.62 | 83.65 | 73.85 |
| Rectangular 12, SAT | 7.97 | 6.93 | 74.23 | 71.79 |
| Rectangular 12, UNSAT | 4 timeouts | 6.87 | — | 75.66 |
| Rectangular 24, SAT | 12.37 | 7.63 | 78.16 | 74.37 |
| Rectangular 24, UNSAT | 4 timeouts | 7.54 | — | 81.46 |
| Incomplete rectangle | 6.86 | 7.14 | 70.65 | 72.14 |
| Mixed control | 11.36 | 11.55 | 75.40 | 76.52 |
| Affine control | 7.07 | 7.19 | 71.93 | 71.66 |

The 12- and 24-variable-per-factor contradictions also timed out in every ElimLin and XL3 repetition. One source equation factored in each full rectangle, and zero factored in each control. The 24-variable-per-factor UNSAT certificate was 11,815 bytes, plus a short source factor trace. The factorization checker multiplies each claimed pair and checks that its zero cases produce the emitted graph. It then checks the supplied original SAT witness or terminal UNSAT certificate. The test suite also exercised all four affine constant combinations over their full Boolean input space and rejected an altered source trace.

The experiment meets the additional-solve gate on the rectangular family. The largest median overhead on a nonfactoring control was 0.28 ms solver-only and 1.49 ms with checking. The mode remains explicit for native ANF and requires two affine factors on disjoint supports. Branching coverage here is the encoded zero-factor disjunction. Explicit external branching, overlapping factors and higher-degree factor search require separate experiments.

```sh
cmake --build --preset release
python3 tools/bench/anf_run.py --experiment factor --cpu 3 \
  --repetitions 4 --core-seconds 288 --output results/anf-factor
```
