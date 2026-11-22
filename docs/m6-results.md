# M6 ElimLin results

The solver accepts native Boolean ANF and can derive ANF from a structured circuit. Square-free monomials share an exact Boolean-ring representation. The bounded pass combines rows by nonlinear monomial columns, extracts short affine consequences, substitutes linear equations and propagates products equal to one. The complete SAT encoding remains available after a limit. A proved constant query needs only its constant clause. [Boolean polynomial rings](https://doc.sagemath.org/html/en/reference/polynomial_rings/sage/rings/polynomial/pbori/pbori.html)

The independent checker reconstructs the unmodified native ANF structure, replays the source equations and each algebraic operation, and checks that the emitted query adds exactly the derived consequences. It then independently checks the emitted CNF and its terminal certificate. Release and ASan/UBSan passed 48 exhaustive ANF oracle systems, the ElimLin regression from the plan, scoped and mutated proofs, limit fallback and all previous tests.

The development run at frozen tree `d6a3861f85810b72e1ce7505f07ca159fb8d76dc` found that proved contradictions still spent time encoding dead logic. The follow-up at frozen tree `16fb271c9b2408cf88fc1781ae14e4a92a51031b` compiled proved constants directly and used fresh lifted-graph sizes and seeds. It retained both controls for regression comparison. Each run preflighted 320 solver core-seconds on CPU 3.

| Confirmation group | GF(2) root median suite time | ElimLin plus GF(2) median suite time |
| --- | ---: | ---: |
| Three lifted UNSAT cases | 28.12 ms | 21.72 ms |
| Three lifted SAT cases | 27.68 ms | 33.37 ms |
| All eight cases | 71.36 ms | 71.01 ms |

The follow-up verified all 128 candidate runs. On the largest lifted contradiction the median dropped from 10.25 ms to 7.60 ms with ElimLin. The same optimization increased median time from 10.11 ms to 12.65 ms on the paired SAT case. The Bosphorus 4.1.0 reference produced 20 independently checked SAT models and 12 agreeing, uncertified UNSAT answers. Its timing is recorded in a separate runtime column. [Bosphorus release](https://github.com/meelgroup/bosphorus/releases/tag/release/v4.1.0)

ElimLin passes the targeted lifted-UNSAT gate and remains opt-in because SAT pays additional analysis cost. The source snapshots, derivations, CNF proofs and full timing records live under `results/m6-anf` and `results/m6-confirm`.

```sh
python3 tools/bench/anf_run.py --experiment m6-confirm --cpu 3 --repetitions 4 --core-seconds 320 --output results/m6-confirm
```
