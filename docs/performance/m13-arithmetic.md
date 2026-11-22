# M13 · Certified arithmetic equivalence

The AIGER miter path accepts `--arithmetic-proof FILE` for an optional bounded pass over the two original graphs. The multiplier pass recognizes the exact half- and full-adder structure and follows the weighted sum of every output back to partial products on the original input positions. The independent checker verifies each local weighted identity on its small Boolean cut, then checks the whole ordered product interface modulo the full output width. Since there are exactly as many output bits as the modulus requires, this proves equality of each bit. The prefix and ripple pass recognizes carry generate and propagate intervals. Its separate checker compares the full output functions in a reduced decision diagram with interleaved operand inputs.

The certificate binds the exact bytes of both input files. It proves unconditional equivalence, which also covers any valid primary-input assumption scope. A successful pass reduces the residual query to false. Without a recognized full identity the arithmetic artifact is empty and the usual packed and CaDiCaL path solves the unchanged query. SAT witnesses are checked against both original graphs. Enable the pass explicitly on arithmetic miters, so callers selecting a conventional-only certificate continue to receive the conventional proof path.

The [locked fixtures](../../benchmarks/performance/m13-arithmetic.json) used CPU 5, a 30-second solver limit, three matched repetitions on multiplier equivalence and eleven on the remaining cases. The old polynomial pilot was run on both original circuits; its verdicts were checked separately, and a reported mismatch only counted if the assignment also distinguished the two circuits. The ABC lane starts from the identical source miter and includes conversion and ABC in solver time. The source checker and the two budgets are separate.

| Miter | Frozen total (ms) | Pass disabled total (ms) | Arithmetic total (ms) | ABC total (ms) | Polynomial total (ms) | Frozen / arithmetic |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Array / Wallace 6×6 | 904.90 | 904.35 | 78.27 | 1,336.30 | 283.19 | 11.56× |
| Array / Wallace 8×8 | 11,358.11 | 11,330.26 | 80.69 | 16,577.88 | 649.96 | 140.76× |
| Ripple / prefix 16-bit | 262.24 | 260.54 | 78.97 | 325.03 | — | 3.32× |
| Ripple / prefix 32-bit | 395.59 | 396.36 | 98.11 | 412.02 | — | 4.03× |
| Swapped carries | 74.53 | 73.56 | 75.26 | 162.68 | inconclusive | 0.99× |
| One operand pair | 80.09 | 80.09 | 80.24 | 188.25 | inconclusive | 1.00× |

Medians include independent checking. The multiplier certificates were 1,266 and 2,332 bytes. The frozen solver's terminal DRAT artifacts alone were 351,647 and 9,745,696 bytes, with separate source bridge artifacts. All 200 AIGER pipeline trials and six polynomial equivalence trials were verified. The polynomial pilot was inconclusive on the 22 mutant trials. All AIGER profiles found a verified counterexample on both mutants.

The new explicitly selectable path exceeds the 2× target at both multiplier widths. Across the two SAT controls the sum of solver medians was 4.69% above the frozen binary and 5.31% above the same binary with the pass disabled. A repeat with order seed incremented by one gave increases of 4.78% and 4.35%, respectively. The configured source proof path stays opt-in. [Primary trial rows](m13-trials.csv) · [Control repeat rows](m13-controls-repeat.csv)

```sh
python3 tools/bench/performance_arithmetic.py build/performance/m13-locked
cmp benchmarks/performance/m13-arithmetic.json build/performance/m13-locked/manifest.json
python3 tools/bench/performance.py run build/performance/m13-locked/manifest.json \
  results/performance-m13 --baseline build/performance/base/hybrid-sat --cpu 5
```

The targeted tests cover renumbered AIGER literals, reversed gate rows, a corrupted carry step, the single-operand-pair model and collision of proof and input paths. Release and ASan/UBSan passed all twelve test targets.
