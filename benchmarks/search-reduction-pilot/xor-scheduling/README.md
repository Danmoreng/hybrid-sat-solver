# Measured scheduling for maintained XOR

Commit `c9a82c0` adds `--xor-observation=gated`. It keeps the active-only initialization rule and skips maintained callbacks for components made entirely of unit and binary XOR relations. Their source clauses already propagate each relation. All original constraints remain loaded, and root reductions continue to run. The optional `--xor-component-stats` flag emits each component's dimensions, input terms, peak sampled basis terms, observed variables, offered implications and conflicts, and time spent in assignment updates, undos and explanation construction. Diagnostic arms are separate from timed promotion arms.

All 189 trials verified, including 81 UNSAT proofs. Both Release and ASan/UBSan/LeakSanitizer passed 14/14. Times below include the independent checker and are medians of three rotated trials.

| Input | Root only, ms | Maintained all, ms | Maintained gated, ms | Observed all → gated |
|---|---:|---:|---:|---:|
| Binary forest, native | 42.33 | 44.17 | 42.68 | 1,536 → 0 |
| Binary forest, equivalent CNF | 42.79 | 43.76 | 43.08 | 1,536 → 0 |
| Binary and ternary components, native | 38.74 | 40.05 | 39.01 | 1,096 → 72 |
| Local ternary contradiction | 39.15 | 39.10 | 38.79 | 66 → 66 |
| Plain CNF control | 32.65 | 32.47 | 32.57 | 0 → 0 |

The binary components offered no extra implications or conflicts. For the first native binary forest repeat, maintenance took 78.8 µs in updates and 42.2 µs in undos. The gate removed this work. On the mixed fixture the ternary component remained observed, and the sampled peak in its 48-by-72 basis was 283 terms versus 144 input terms. Coverage held and checked-time differences were below the 20% gate. The explicit modes remain experimental.

On the 603-variable inconsistent cycle, the root-block arm split it into three blocks and needed a backend to close the query. The degree-two graph derived a contradiction from 603 source rows without a backend. On the 820-variable higher-arity contradiction, nine bounded root blocks and the degree-two graph both needed CDCL. Packed affine elimination used the full covered system and verified in 41.36 ms with a 136-byte proof, versus 93.80 ms and 360,400 bytes for the root-block arm.

A separate frozen guarded-ternary control produced extra verified coverage through maintained XOR. Both maintained variants verified all three UNSAT repeats in about 40 ms checked, with 923-byte proofs. Both root-only binaries reached the 1 MiB file cap in all six UNSAT attempts. At the first diagnostic repeat, the maintained component offered four conflicts and one implication, with 2.1 µs of explanation construction. Both gate settings kept all 75 ternary variables observed. The companion SAT case verified in all arms. [Follow-up design](guarded-control/design.json) · [Follow-up trials](guarded-control/trials.csv) · [Follow-up component traces](guarded-control/component-traces.json)

[Design](design.json) · [Frozen cases](cases.json) · [Executable and resource lock](freeze.json) · [Trials](trials.csv) · [Component traces](component-traces.json) · [Summary](summary.json)
