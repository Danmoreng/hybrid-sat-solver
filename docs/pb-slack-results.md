# Weighted pseudo-Boolean slack results

The weighted source reader accepts signed literals, positive integer coefficients and signed 64-bit bounds. It keeps exact repeated coefficients and rejects overflowing row totals. The carry-save encoding represents the full weighted query. The opt-in slack pass groups complementary terms, uses checked interval reasoning and emits an original-row trace with the scoped consequences.

Independent validation directly counts weighted classes for SAT. For UNSAT it replays the interval trace and checks the complete output proof. A separate ripple-adder bridge covers cases where arithmetic does not close the trace. Release and ASan/UBSan passed all ten targets, including 5,160 exhaustive weighted assignments, rejected trace mutations, assumption scope checks, coefficient overflow and high-bit encodings.

The measured content tree was `ce66cca9b441ae0783669a2385c564711b903bdf`. Eight weighted source cases ran four times on CPU 3 with a two-second solver limit. Times below include parsing, analysis and encoding. Bitwuzla 0.10.0 uses the same original weighted constraints with exact unsigned bit-vector sums. Bitwuzla UNSAT timing is a separate uncertified reference.

| Weighted source | Complete encoding | Encoding plus native slack |
| --- | ---: | ---: |
| Linked 35-variable UNSAT | 60.004 ms, 29,692 clauses | 5.404 ms, 1 clause |
| Linked 91-variable UNSAT | 108.396 ms, 88,089 clauses | 5.509 ms, 1 clause |
| Linked 35-variable SAT | 650.560 ms | 481.605 ms |
| Whole suite median PAR-2 | 4.842 s | 4.514 s |

Each candidate profile verified 28 of 32 trials. The 91-variable SAT control reached the limit in all twelve runs, including Bitwuzla. Bitwuzla verified 12 SAT models and returned 16 agreeing, uncertified UNSAT answers. No checker rejected a candidate answer. The weighted equality gap triggered a complete solve with both candidate settings. The two linked contradictions meet the targeted promotion criterion. Keep slack opt-in while building arithmetic-specific search extensions.

The source runner also replayed the unchanged eight M8 cardinality fixtures as a compatibility check. Raw records and exact inputs are in local `results/pb-slack` and `results/pb-cardinality-compat`.

```sh
python3 tools/bench/cardinality_run.py --experiment weighted --cpu 3 --repetitions 4 --core-seconds 192 --output results/pb-slack
```
