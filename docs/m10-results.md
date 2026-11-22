# M10 adaptive policy results

The adaptive selector uses a bounded sample of the original clauses plus native XOR row types. It logs the reason, equation coverage, final settings and time. In the development comparison all four candidate policies used the same certificate regime. The measured tree was `d001889ad4a81e832a7a398a9bea3ad5455c7dae`. The two suites used four repetitions, CPU 3 and a two-second solver cap. Release and ASan/UBSan passed targeted policy decision and certificate tests.

| Policy | Identical CNF median PAR-2 | Native XOR median PAR-2 | Verified |
| --- | ---: | ---: | ---: |
| Off | 4.2641 s | 4.6419 s | 56/64 |
| Fixed root | 0.2558 s | 0.6487 s | 64/64 |
| Always | 0.1789 s | 0.0452 s | 64/64 |
| Adaptive | 0.1656 s | 0.0447 s | 64/64 |
| Kissat | 0.9435 s | — | 36/36 |
| CryptoMiniSat parity | 0.6422 s | 0.2022 s | 64/64 |

Adaptive reduced median suite PAR-2 against fixed by 35% on identical CNF and 93% on native inputs. The guarded UNSAT case took 17.2 ms on CNF and 6.3 ms on native XOR, compared with 100.7 ms and 597.7 ms for fixed root. The adaptive selector cost a median 0.112 ms on CNF and 0.004 ms on native XOR. It stayed within the per-case regression budget on the two ordinary CNF controls. Kissat still led the pigeonhole control, at 27.6 ms versus 81.4 ms adaptive.

The predeclared gate passed. Freeze the named adaptive profile for M12 and retain the existing standalone default. The eight timeouts occurred with the off policy. There were 348 independently verified runs and no other failure. Logs and exact commands are in local `results/m10-policy` and `results/m10-policy-native`.
