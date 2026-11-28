# Single-core SHA-256 frontier campaign

The reference is commit `2478dc6ba2f47caeb43991ea9f30133b70fba935` with executable SHA-256 `81e9133c1ec56d6fea77685cfd2a9b9938337c2a3e1283b947435f0a98664f0d`. Reuse the original SHA-256 inputs and independent checkers in the [M50 report](../post-release/README.md). The [M50 freeze](../post-release/freeze.json) identifies the exact compiler, profiles and input manifests. The objective is a verified 32/32 in each original format with one executable and 300 seconds per solver invocation on CPU 5 of a Ryzen 5 7600. Independent original-input and digest verification has its own allowance.

## M51 · Baseline and sustained controls · Adopted

The binary and all 64 formula hashes matched the freeze. CPU 11 is the SMT sibling of CPU 5. Scored runs used CPU 5 one process at a time with CPU 11 idle. The governor was `powersave`. The host provided frequency and temperature telemetry but no `perf` executable. The ignored `results/frontier32/reference/` directory holds the preserved executable and build records, and `results/frontier32/m51-environment.txt` holds the local telemetry snapshot.

[M50 frontier control rows](m50-frontier-controls.csv) preserve the four timeout cases, plus the solved AIG 30 and CNF 30/31 controls. The frontend estimate uses time to fallback minus the packed stage on timed-out cases. It uses parse and recovery setup diagnostics where a completed invocation recorded them. CNF 32 and AIG 32 used the same enumeration, but the CNF plan had 44,350 operations and generated 1,719,067 bytes versus 110,208 operations and 3,389,968 bytes for AIG. Both stopped at their 60-second packed ceiling and entered complete backend search.

The interval runner accepts repeated, exact `--start` offsets and validates every fingerprint and input hash. Rerunning the exact configuration reuses completed intervals. An independently known nonempty interval remains a separate diagnostic. Solver profiles do not use public witness information.

The table reports median generated AVX-512 throughput across three equally sized windows near the beginning, middle and end of each input domain. Rates are millions of assignments per second. [All 80 interval trials](m51-intervals.csv)

| Unknown bits | CNF 8M | CNF 128M | AIG 8M | AIG 128M |
|---:|---:|---:|---:|---:|
| 29 | 13.82 | 13.95 | 7.88 | 7.54 |
| 30 | 13.93 | 13.47 | 5.31 | 5.30 |
| 31 | 13.76 | 13.78 | 9.12 | 8.85 |
| 32 | 16.98 | 15.49 | 5.43 | 5.36 |

At 32 bits the nonempty 8M controls matched across generated and interpreted AVX2 and AVX-512. Generated AVX-512 reached a median of 16.65 M/s (CNF) and 5.41 M/s (AIG). Generated AVX2 reached 10.29 M/s and 4.52 M/s respectively. The interpreter rates were 6.84–7.52 M/s for CNF and 3.19–3.24 M/s for AIG. All checked windows matched their expected witness or empty fingerprint. Resuming the first multi-window control regenerated a byte-identical CSV without rerunning the solver.

CPU frequency samples stayed near 5.15 GHz while the longer windows ran. Shifting the window within the assignment domain did not close the AIG throughput gap. Relative rates across AIG widths differed from the cold M50 process results. These observations made scratch and generated-code layout the next variables to isolate.

```bash
base=results/frontier32/reference/hybrid-sat
out=results/frontier32
for track in cnf aig; do
    if [[ $track == cnf ]]; then mode=(--fusion both); else mode=(--aig-copt auto); fi
    taskset -c 5 python3 tools/bench/frobenius_intervals.py "$out/m51-$track-example" \
        --binary "$base" --track "$track" --public 32 --max-free 32 --cpu 5 "${mode[@]}" \
        --kernel avx512-ternary-grouped --codegen avx512 --assignments 134217728 \
        --start 19 --start 2080374821 --start 4160749485 --repetitions 1 --timeout 45
done
```

### Evaluation splits

The [development split](development.json) contains 20 representations of eight source tasks. The [holdout split](holdout.json) contains 14 representations of five separate source tasks, including a late SHA-256 query with 32 unknown bits. Equivalent formats and renamed inputs stay with their source task. Both manifests were sealed before the M52 comparison. The generator is the pinned M43 generator and the adder/MUX encoder is the frozen M50 binary. The holdout inputs are reserved for the final candidate.

## M52 · Caller-bounded frontier allowance · Opt-in

The isolated cap-only binary is SHA-256 `0f16edd7539aa0faf176017c102f38c2b092ff3cb0a5fa27d2cd3200317f0fd2`. Its only solver-source change raises the explicit packed budget ceiling. Every trial below uses the existing search order and the same external 300-second solver cap. [Cap-only trial records](m52-cap-only-trials.csv)

| Case | Packed ceiling | Verified | Solver wall time or work at the ceiling |
|---|---:|---:|---|
| AIG 29 | 120 s | 3/3 | 95.847–99.001 s, 506,952,192 assignments per run |
| AIG 31 | 120 s | 3/3 | 93.117–94.200 s, 506,952,192 assignments per run |
| CNF 32 | 225 s | 0/2 | 2.19–2.20 billion assignments, then complete fallback until the outer limit |
| AIG 32 | 225 s | 0/1 | 1.71 billion assignments, then complete fallback until the outer limit |
| CNF 32, prior review control | 285 s | 1/1 | 277.555 s solver, 0.460 s independent check, 2,654,435,840 assignments |

The caller-aware solver raises the validated explicit ceiling to 285 seconds and separately retains the normal one-quarter fallback reserve. The opt-in `--packed-frontier` requires a wall allowance, with 15 seconds retained for fallback at a 300-second cap. Parsing and prior setup reduce the allowance from process entry. The path requires at least 27 free inputs, at least 60,000 graph nodes and eligible generated code. Other queries retain their ordinary profile limits. Reported diagnostics include the effective ceiling, whether the frontier was active, the actual work, and the fallback entry time. `--packed-progress` enables coarse diagnostic samples. The complete backend remains available.

The tested code is `1389f3c`, Release SHA-256 `efc662f31faeb646740967938c5a03f1768e2e3a57bd614f64522f584843214a`. Release and ASan/UBSan Debug each passed all 12 CTest targets.

| Case | Forecast solver / checker (s) | Fixed solver / checker (s) | Assignments per verified run |
|---|---:|---:|---:|
| AIG 29 | 95.942 / 0.357 | 95.328 / 0.359 | 506,952,192 |
| AIG 31 | 92.852 / 0.351 | 94.600 / 0.354 | 506,952,192 |
| CNF 32 | 269.010 / 0.462 | 269.277 / 0.454 | 2,654,435,840 |

AIG 32 timed out in both budget modes. The forecast run reached 2,171,425,792 assignments at 7.63 M/s and the fixed run reached 2,173,437,440 at 7.64 M/s. Both used about 284.94 packed seconds before fallback. About 9.32 M/s is required at that allowance, roughly 22% more throughput. The 2-second caller control entered fallback at 0.063 seconds with zero assignments.

All 18 mixed controls verified, including six independent Tseitin UNSAT checks. With the frontier explicitly requested on the 16-round 32-bit SHA control, the median remained 34.09 ms versus 34.89 ms for the general profile. Both AIG 29 and 31 and CNF 32 reproduced with the caller-aware budget. The unresolved AIG 32 case motivates the scratch and plan experiments. [Caller-budget and scoping trial records](m52-frontier-trials.csv)
