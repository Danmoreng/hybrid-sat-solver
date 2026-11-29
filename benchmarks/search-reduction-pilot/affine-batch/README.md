# Scoped affine batches and kernel selection

Commit `a696fa4` adds `--affine-decision=session`, which reuses a sparse affine basis within a native CNF-XOR `--batch` process. Reuse requires the same variable universe and the same ordered sequence of normalized original rows. Each query temporarily inserts its own assumption rows. It clears those insertions and restores the base counters after the decision. An UNSAT certificate uses the current source digest, the current assumption order and original row ordinals. The tests cover a conflicting scope between satisfiable scopes, changed base rows, reordered rows, and replay with the wrong scope. Both Release and ASan/UBSan/LeakSanitizer suites passed 14/14.

The same commit adds `--affine-decision=auto`. It chooses a sparse or packed kernel from the estimated initial row storage. Sparse selection won on estimated storage for all 12 queries of the 3,072-variable family. The packed kernel was selected for the two smaller, denser families. The work counters have representation-specific units.

Every one of the 432 queries verified, including 144 UNSAT proofs. Each median covers three rotated batches of 12 queries. Times are milliseconds per batch. The checked result includes a separate independent verification for each query.

| Family | Sparse solver / checked | Auto solver / checked | Session solver / checked |
|---|---:|---:|---:|
| Sparse, 3,072 variables | 41.45 / 818.21 | 41.39 / 820.75 | 38.07 / 814.12 |
| Dense, 384 variables | 25.89 / 695.78 | 23.27 / 698.87 | 23.61 / 698.28 |
| Small control, 80 variables | 5.78 / 420.78 | 5.77 / 417.88 | 5.64 / 418.68 |

For the large sparse fixture, reuse reduced the measured sparse elimination work from 1,027,806 to 120,812 units over 12 queries, an 88% reduction. Eleven queries reused the full 8,549-base-row system. Reading and checking the scoped instances dominated elapsed time, and neither experimental variant met the checked-time gate. Both remain opt-in.

[Design](design.json) · [Frozen queries](cases.json) · [Executable and resource lock](freeze.json) · [Batch trials](trials.csv) · [Individual outcomes](query-results.csv) · [Summary](summary.json)
