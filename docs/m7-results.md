# M7 XL and local Gröbner results

The four optional profiles use bounded degree-two and degree-three XL, and local S-polynomial reduction under graded or lexicographic leading terms. Boolean field pairs preserve square-free variable idempotence. The expansion limits and the pre-allocation estimate are in the [experiment specification](m7-experiment.md). The largest recorded forecast was 3,434,848 bytes. The largest generated trace had 1,395 rows. All multiplications and subsequent substitutions are replayed by the independent ANF checker.

Release and ASan/UBSan passed all six CTest targets. The ANF target checked 48 generated Boolean systems in all six modes, checked certified contradictions and rejected an altered multiplication origin in each new mode.

The comparison ran from frozen tree `ab599141c89fd9647581b46fc259f4d5a0e02f54d`. It used logical CPU 3, a two-second solver limit and three runs of each case. The 168 trials had a 336-core-second preflight bound.

| Profile | Certified | Median full-suite PAR-2 |
| --- | ---: | ---: |
| ElimLin | 24/24 | 60.30 ms |
| XL degree two | 24/24 | 60.44 ms |
| XL degree three | 24/24 | 79.63 ms |
| Graded local pairs | 24/24 | 63.86 ms |
| Lexicographic local pairs | 24/24 | 64.58 ms |

The established local Bosphorus F4 variant took 78.93 ms on the 12-variable random instance, compared with 458.99 ms for its local lexicographic variant. Their 24 SAT models across the two profiles were checked. Their 24 UNSAT answers agreed with independently certified outcomes and retain uncertified status in the reference lane.

The extended methods reached the same verified solve count as ElimLin. XL2 was close to neutral and the other three profiles added runtime on this suite. The promotion gate was unmet, so all four stay experimental and opt-in. The local `results/m7-nonlinear` directory contains the frozen inputs, proofs, logs and complete report.
