# Certified sparse and packed affine decisions

Commit `7830bec` extends the existing elimination kernels to decide fully affine queries with `--affine-decision=sparse` or `--affine-decision=packed`. A consistent system yields a complete model. An odd zero row yields an inconsistency, with a symmetric difference of original equations when a proof is requested. Uncovered constraints, work or storage caps, provenance caps, and incompatible requested certificate formats take the complete solver path. Native signed rows, original units, and temporary assumptions have separate, stable ordinal ranges. For recovered DIMACS parity the certificate reuses original clause indices and the existing CakeML XLRUP checker. The native certificate independently reconstructs the selected source XORs from the exact input snapshot and scope.

All 96 trials verified, including 36 UNSAT answers and 60 SAT answers. The three variants shared CPU 5, rotated order, a two-second solve limit, a 180-second check limit, and a 1 MiB file cap. Times are medians of solver and independent checker wall time combined, in milliseconds. `Flat` is the same binary with the experiment disabled. The test suites passed 14/14 in Release and 14/14 under AddressSanitizer, UndefinedBehaviorSanitizer, and LeakSanitizer.

| Input | Flat | Sparse | Packed | Flat / affine UNSAT proof bytes |
|---|---:|---:|---:|---:|
| Native SAT, 384 variables | 40.15 | 38.70 | 38.54 | |
| Native UNSAT, 384 variables | 52.75 | 40.09 | 39.72 | 78,388 / 136 |
| Native SAT, 3,072 variables | 54.78 | 43.07 | 44.02 | |
| Native UNSAT, 3,072 variables | 89.97 | 49.92 | 49.44 | 43,032 / 140 |
| Recovered CNF SAT, 384 variables | 36.27 | 33.36 | 33.21 | |
| Recovered CNF UNSAT, 384 variables | 76.85 | 44.18 | 42.83 | 20,712 / 218 |
| Mixed native CNF-XOR control | 33.15 | 33.38 | 33.34 | |
| Ordinary CNF control | 31.69 | 32.30 | 32.27 | |

Each contradiction case clears the 20% checked-time gate. The 3,072-variable SAT case clears it with the sparse kernel. The mixed and ordinary controls fell back and stayed within the 5% checked-time limit. The ordinary control's roughly 0.7 ms additional solver time includes parity recognition. The explicit selectors preserve the published default, whose full-workload performance was outside this comparison.

The largest consistent fixture had rank 3,048 and nullity 24. The largest recorded provenance allocation for that fixture was 24,384 bytes. These results cover a triangular seeded family and exact short parity encodings. They provide no evidence of rank or dimensional reduction in the primary variables of full SHA queries.

[Design](design.json) · [Frozen cases](cases.json) · [Executable and resource lock](freeze.json) · [Trials](trials.csv) · [Summary](summary.json)
