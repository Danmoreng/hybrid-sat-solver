# Exact weighted carry results

`--pb=carry` recognizes the five-term full-adder relation conservatively and adds checked binary clauses after native slack propagation. The evaluator uses the original signed terms, and the independent checker enumerates the original arithmetic assignments under the exact scope. The trace identifies each row and binary clause. Other weighted shapes retain the earlier slack and complete encoding.

The measured source tree was `8527553ebb3429095d1c8112cff0a040bab2de5c`. Six source cases ran four times on CPU 3 with a two-second cap. Both solver configurations independently verified all 24 answers. The Bitwuzla reference verified 16 SAT models and supplied eight agreeing, uncertified UNSAT answers.

| Source measure | Slack only | Slack and carry |
| --- | ---: | ---: |
| Median suite PAR-2 | 37.59 ms | 39.87 ms |
| 32 linked adders, UNSAT | 7.198 ms | 8.004 ms |
| 32 linked adders, CNF clauses | 2,590 | 3,742 |
| 12-bit ripple output, SAT | 5.912 ms | 6.057 ms |

The linked 32-adder case produced 192 independently replayed binary clauses, and the nonmatching weighted control produced zero. Explicit extra constraints increased encoding size and end-to-end cost by about 6% on this suite. Keep carry reasoning opt-in. All 32 single-adder input/output patterns agree with exact arithmetic, and the independent checker rejects a changed carry-clause sign. Raw rows are in local `results/pb-carry`.

All ten Release and ASan/UBSan targets passed. Rerun with `python3 tools/bench/cardinality_run.py --experiment carry --cpu 3 --repetitions 4 --core-seconds 144 --output results/pb-carry`.
