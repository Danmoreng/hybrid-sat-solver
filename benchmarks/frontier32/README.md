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

## M53 · Aligned wide scratch · Adopted

Each wide block now has a 64-byte size and alignment, verified at compile time. Its words retain their layout and ordinary object lifetime. The aligned Release executable is SHA-256 `055ee14a22dfbfb19f8bd9fa640544e1854dd985699a626a5b36ed03fdd68094`. The circuit tests passed with portable, AVX2, AVX-512 and disabled-ISA paths.

The isolated allocation probe used one executable with ordinary, forced aligned and forced 32-byte-offset allocations. All 42 fingerprints matched within their format and interval, including the nonempty control. The rates below are millions of assignments per second. [Same-binary alignment trials](m53-alignment-trials.csv)

| Format and window | Ordinary (offset) | Forced aligned (offset 0) | Forced offset 32 |
|---|---:|---:|---:|
| CNF 8M, medians of six | 16.585 (0) | 16.362 | 13.994 |
| CNF 128M | 16.959 (0) | 16.205 | 13.824 |
| AIG 8M, medians of six | 7.890 (32) | 9.007 | 7.878 |
| AIG 128M | 7.865 (32) | 8.722 | 7.532 |

The AIG alignment improvement was 1.145× in paired 8M windows, with all six comparisons favoring alignment. For CNF, the ordinary allocator already returned offset zero. The controlled offset-32 comparison confirmed an alignment benefit of 1.185× on the same binary. A separate 128M interval with the production aligned executable sustained 8.96 M/s on AIG 32 and logged coarse progress. These rates leave the full AIG trial close to the 285-second allowance.

The full aligned AIG 32 trial evaluated 2,495,521,792 assignments at 8.77 M/s and entered fallback at 285.000 seconds. It timed out at the outer limit, about 159 million assignments short of the witness. Reaching the witness at the same allowance requires about 6.2% more throughput. [Full aligned trial](m53-full-trial.csv)

An independent PMU diagnostic used the available per-task Linux counters on two matching 32M windows. The reference and aligned binaries had essentially the same retired instructions per assignment in each format, about 673 for AIG and 362 for CNF. The scaled AIG L1 instruction-cache misses per assignment changed from 0.656 to 0.361, while instruction TLB misses changed from 0.171 to 0.332. The counters ran during roughly 75% of the measured time. This single process pair highlights sensitivity to code and data layout. The controlled scratch comparison above isolates the alignment effect.

## M54 · Direct AIG ternary cuts · Opt-in

`--packed-aig-fuse=off|maj3|xor3|both` selects direct AIG plan fusion. The options for recovered CNFs and for direct AIG are independent. The planner retains up to six bounded cuts per graph node. It verifies each accepted three-leaf truth table again across all eight assignments at the final cut boundary. Cut interiors use explicit node IDs and fan-out. Backward planning from the query output keeps intermediates used elsewhere. The source graph and the proof and encoding paths retain their original signals. Ordinary solves with the option enabled plan cuts on graphs with at least 30,000 nodes and 18 free inputs. Diagnostic intervals can force fusion on small fixtures.

| AIG 32 fusion | Plan operations | MAJ3 | XOR3 | Scratch slots | Generated bytes | 8M median (M/s) | 128M (M/s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Off | 110,208 | 0 | 0 | 2,233 | 3,389,968 | 9.053 | 8.805 |
| Majority | 64,079 | 15,387 | 0 | 2,134 | 2,130,849 | 14.548 | 14.903 |
| XOR3 | 90,469 | 0 | 19,739 | 2,278 | 2,980,264 | 10.425 | 9.968 |
| Both | 44,340 | 15,387 | 19,739 | 2,061 | 1,718,880 | 16.076 | 16.482 |

The 128M AIG 32 window included one known witness and matched fingerprints across all four variants. Both fusions together beat the aligned, unfused plan by 1.872×, with about 26 ms spent on cut planning. The two fresh SHA controls gained 1.80× and 1.77× in short matched windows. The fresh 24-input adder/MUX control gained about 1.71× with both fusions and showed similar throughput with majority alone. The planner counts profitable select cuts. It only replaces majority and parity in this mode.

An independent evaluator checked the complete truth tables of a fresh carry-save network and a permuted-port copy. Portable, AVX2 and AVX-512 all matched their original-graph fingerprints, with fusion on and off. Source tests also cover signed inputs, aliased leaves, constants and observations that share a cut interior. Release and ASan/UBSan Debug passed all 12 CTest targets. The final clean Release binary, SHA-256 `eda8966b8e371b96a7bfb25321ea12555dcdb55b55a5b86ee2033b3e57b104bf`, reproduced 16.419 M/s in the 128M nonempty window. [Interval trials](m54-interval-trials.csv) · [Carry-save controls](m54-carry-save-controls.csv)

### First complete checkpoint

One frozen executable verified 32/32 CNFs and 32/32 AIGs in 64 fresh processes on CPU 5 with a 300-second solver cap and no early stopping. The 32-bit CNF took 165.731 s and the 32-bit AIG took 161.752 s. The independent original-input and digest checks took 0.457 s and 0.351 s respectively. The two solver PAR-2 sums were 290.609 s and 282.991 s. The audit checked original input hashes, the common binary hash, the exact flag set per format and every digest. The source rollback point is `9640736`. [Frozen checkpoint](coverage-checkpoint.json) · [All 64 checked trials](coverage-checkpoint-trials.csv)

## M55 · Generated evaluation throughput

### Instruction tiling · Rejected

The experiment ran tiles of 64, 256 and 512 operations across 1, 2, 4 or 8 independent 512-assignment groups. It kept per-group aligned scratch, processed the output masks in enumeration order and checked unaligned partial batches and first-witness selection. All 78 grid fingerprints matched. An 8-group public plan used about 1 MiB of total scratch. In the 128M follow-up, the strongest 512-operation candidates did not consistently improve on the full function. Combining the strongest register schedule with tiles also reduced median throughput. The experimental source patch is in the ignored performance results. [Fixed-work trial rows](m55-fixed-work-trials.csv)

| 128M work | Full function (M/s) | 512-operation tiles, 1 group (M/s) | 512-operation tiles, 2 groups (M/s) |
|---|---:|---:|---:|
| CNF 32 | 16.195 | 16.582 | 16.184 |
| AIG 32 | 17.289 | 16.431 | 15.859 |

### Scheduling and register forwarding · Opt-in

`--packed-order=locality --packed-codegen-forward` prioritizes newly ready consumers in the generated plan and forwards the previous AVX-512 result directly to an adjacent consumer. A store can be eliminated when that consumer is the final user. Dependencies and the final result remain materialized when needed. On an unavailable ISA the ordinary fallback evaluates the original plan. The source and existing depth/type grouped schedules remained controls. The no-forward locality mode slowed both formats despite its shorter operand reuse distance.

| 8M work, median of three (M/s) | Grouped | Grouped + forwarding | Source | Source + forwarding | Locality | Locality + forwarding |
|---|---:|---:|---:|---:|---:|---:|
| CNF 32 | 16.806 | 17.264 | 17.172 | 16.478 | 10.297 | 18.830 |
| AIG 32 | 17.024 | 16.389 | 14.349 | 17.242 | 11.123 | 18.358 |

In two 128M repeats, locality plus forwarding reached medians of 18.655 M/s for CNF and 17.775 M/s for AIG. The grouped controls reached 15.863 and 16.251 M/s. Each format had one verified hit per interval and matching fingerprints across schedules.

### Cold code generation crossover · Opt-in

All 144 matched cold comparisons independently verified. The forced AVX-512 route spent about 3 ms planning the fused CNF program, followed by 11.86 ms of evaluation at 18 bits versus 33.07 ms on the adaptive interpreter. At AIG 20, forced generation reduced evaluation from 69.38 ms to 26.35 ms. Forced AVX-512 at AIG 18 did not generate code. The 2–12-bit controls favored ordinary startup in both formats. At 26 bits both profiles already generated code. [Cold crossover trials](m55-middle-trials.csv)

| Input | Adaptive median (ms) | Forced AVX-512 median (ms) | Solver speedup |
|---|---:|---:|---:|
| CNF 18 | 103.97 | 82.56 | 1.26× |
| CNF 20 | 140.65 | 96.73 | 1.45× |
| CNF 22 | 596.25 | 263.95 | 2.26× |
| AIG 20 | 165.02 | 118.33 | 1.39× |
| AIG 22 | 611.07 | 286.72 | 2.13× |
| AIG 25 | 618.49 | 290.04 | 2.13× |

With the frontier and fusion explicitly selected, the adopted automatic crossover requires at least 18 free inputs for recovered ternary CNF plans and 20 for direct AIG fusion. The graph must have at least 60,000 nodes. The normal automatic cutoff remains 26 free inputs.

The cold, original-input 32-bit runs verified in 146.271 s for CNF and 151.811 s for AIG, from 165.731 and 161.752 s at the complete checkpoint. Independent checks took 0.460 and 0.354 s. The generator avoided 21,622 loads and 771 stores per CNF evaluation group, and 21,509 loads and 741 stores per AIG group. Schedule tests checked the portable fallback, partial intervals and the first witness when two assignments satisfy the query. [Cold 32-bit confirmations](m55-cold-trials.csv)

A separate 32M-window PMU diagnostic matched output fingerprints across the full grouped function, its 512-operation/two-group tiled variant and locality plus forwarding. In CNF, instructions per assignment were 365.13, 365.12 and 318.74 respectively. The corresponding AIG values were 371.69, 373.28 and 327.16. The generic L1 data-read miss counter per assignment rose from 25.35 to 53.40 under CNF tiling and from 25.70 to 52.99 under AIG tiling. Locality plus forwarding reduced the counts to 21.49 and 19.27. These process-level sampled counters support the fixed-work observations.

## M56 · Final frozen validation

The final solver source is `99ef45f8b37821f4828ada377da8795f6c08a561`. Clean Release and ASan/UBSan builds each passed all 12 CTest targets. The [freeze](freeze.json) records the single Release executable, the sanitizer executable, compiler, dependencies, input manifests, exact profile arguments and CPU affinity. The two SHA profiles use the caller-aware frontier limit, and the mixed and competition suites use the general profile.

```bash
# Prepare the original corpus and local checkers using the M50 reproduction guide.
# Run either format from the root of a checkout with the Release solver built.
taskset -c 5 python3 tools/bench/frobenius.py run cnf results/frontier32/replay-cnf {1..32} --cpu 5 --timeout 300 --stop 0 --repetitions 1 --variant 'candidate candidate --frobenius=ryzen --cnf-recovery-index=compact --packed-fuse=both --packed-max-free=32 --packed-frontier --packed-codegen=auto --packed-order=locality --packed-codegen-forward --packed-wall-ms=300000'
taskset -c 5 python3 tools/bench/frobenius.py run aig results/frontier32/replay-aig {1..32} --cpu 5 --timeout 300 --stop 0 --repetitions 1 --variant 'candidate candidate --frobenius=ryzen --copt=auto --packed-aig-fuse=both --packed-max-free=32 --packed-frontier --packed-codegen=auto --packed-order=locality --packed-codegen-forward --packed-wall-ms=300000'
python3 tools/bench/frobenius.py export results/frontier32/replay.csv results/frontier32/replay-{cnf,aig}
python3 tools/bench/frontier32_audit.py results/frontier32/replay.csv
```

The audit requires one binary across both format ladders. Use `--freeze benchmarks/frontier32/freeze.json` when replaying with the exact archived executable to verify its binary hash and both argument lists.

The README figure compares the final matched runs with M50, the public release, Kissat, CryptoMiniSat and the published Frobenius reference. [PNG](ryzen7600-frontier.png) · [SVG](ryzen7600-frontier.svg)

```bash
figure=benchmarks/frontier32/ryzen7600-frontier
python3 tools/bench/ryzen_benchmark_chart.py "$figure.svg" --frontier benchmarks/frontier32
rsvg-convert --width 2712 --output "$figure.png" "$figure.svg"
```

### Public 300-second ladder

The final frozen binary verified every original format/width identity. All 64 trials ran as fresh processes on CPU 5. The audit verified the input hashes, one executable and both frozen option lists. Every answer passed the original-input check and the independent SHA-256 digest computation. [All 64 checked rows](public-trials.csv)

| Format | M50 coverage | First checkpoint coverage | Final coverage | Checkpoint solver sum (s) | Final solver sum (s) |
|---|---:|---:|---:|---:|---:|
| CNF | 31/32 | 32/32 | 32/32 | 290.609 | 255.175 |
| AIG | 29/32 | 32/32 | 32/32 | 282.991 | 254.162 |

Both complete runs solved every case, so the solver sums are also their PAR-2 sums. The final sum improved 12.2% for CNF and 10.2% for AIG. The final profile generated code at CNF 18 and AIG 20, with generation inactive at 12 bits in both formats.

| Final format | Median solver (s) | Median checker (s) | Median total (s) | Median solver peak RSS (KiB) |
|---|---:|---:|---:|---:|
| CNF | 0.0788 | 0.4536 | 0.5359 | 28,076 |
| AIG | 0.0584 | 0.3482 | 0.4089 | 39,096 |

| 32-bit case | Solver (s) | Independent check (s) | Combined (s) | Generated rate (M/s) | Published Frobenius reference (s) |
|---|---:|---:|---:|---:|---:|
| CNF | 149.071 | 0.458 | 149.529 | 17.879 | 106.620 |
| AIG | 144.690 | 0.351 | 145.041 | 18.425 | 87.160 |

The 32-bit trials both visited 2,654,435,840 assignments. The final AIG ran the same enumeration as the earlier timeout. The CPU and machine differ from Frobenius's published Ryzen 9 5950X measurements. [Pinned Frobenius reference](https://github.com/lukehutch/SAT-benchmarks/blob/96b57c7b7e3ed8261f5b647f6253edf97d0c2528/sha256-64r-nonce-scaling/README.md)

### Repeats of the four former misses

The same binary and per-format arguments verified all eight extra runs. Each solver ran in a fresh process, followed by the independent formula or circuit check and the digest check. [All repetition records](frontier-repeats.csv)

| Case | Full ladder (s) | Additional run 1 (s) | Additional run 2 (s) | Smallest margin to 300 s (s) |
|---|---:|---:|---:|---:|
| AIG 29 | 28.518 | 27.741 | 28.779 | 271.221 |
| AIG 31 | 28.619 | 28.593 | 29.343 | 270.657 |
| AIG 32 | 144.690 | 150.253 | 153.772 | 146.228 |
| CNF 32 | 149.071 | 148.074 | 148.198 | 150.929 |

### Mixed SAT and UNSAT regression

The two general profiles verified the same 29/30 inputs, with 19 SAT witnesses and ten independently checked UNSAT proofs each. The 64-round SHA UNSAT control with 16 unknown bits timed out in both profiles. The matched PAR-2 sums were 66.845 s for M50 and 66.811 s for the final solver. Median checked wall time was 49.68 ms for M50 and 48.87 ms for the final solver. [Paired mixed trial rows](mixed-trials.csv)

### Previously opened holdouts

Both profiles verified 24/25 representations of the nine original M50 holdout tasks, with at least one checked representation of every task and full coverage on eight. The shuffled 22-bit CNF reached the 75-second cap in both runs. The solver diagnostics selected `recover=0` on that input. The independent UNSAT proof verified in both profiles.

Both profiles verified all 18 historical representations and all six source tasks. The final solver won all 18 historical pairs, with a median paired solver speedup of 2.251×. A distributed clause sample for the shuffled CNF selector remains a separate experiment with its own controls.

### New sealed holdouts

The frozen solver verified 13/14 representations on the single protected run, including 12 SAT witnesses and one independently checked UNSAT proof. It verified at least one representation of all five source tasks and every representation of four. The shuffled 26-bit CNF hit the 300-second limit with recovery disabled. Its original and renamed versions verified. [Old, historical and new holdout rows](holdout-trials.csv)

| Fresh late 32-bit holdout | Solver (s) | Independent check (s) | Combined (s) |
|---|---:|---:|---:|
| CNF | 222.291 | 0.467 | 222.758 |
| AIG | 221.582 | 0.376 | 221.958 |

Both representations evaluated 3,841,761,792 assignments and passed the original-input and digest checks. CPU 5 was pinned throughout. Part of this holdout stage overlapped with separate SAT Competition pairs on physical cores 0–4. The public ladder and all its additional repetitions completed before the overlap.

### Locked SAT Competition regression

The two general profiles ran on the same 24 locked inputs, with a 300-second solver cap, a separate 300-second checker cap and a 1 GiB proof-file cap. Each pair used the same input bytes and physical core. The pairs occupied six physical cores, with variant order rotated. [All 48 paired records](competition-trials.csv)

| Profile | Verified | Solver timeouts | Proof-file limits | Checker timeouts | PAR-2 sum (s) |
|---|---:|---:|---:|---:|---:|
| M50 | 10/24 | 5 | 9 | 0 | 8,942.566 |
| Current | 10/24 | 5 | 9 | 0 | 8,920.682 |

Both profiles verified the same seven SAT and three UNSAT cases. Each of the nine file-limit cases reached exactly 1,073,741,824 proof bytes for both profiles. Independent checks accepted all submitted witnesses and all six retained UNSAT certificates. The archive audit matched all 48 identities and the hashes of the six proofs. Across the ten checked pairs, the median solver speedup was 1.007×. Median combined time was 33.539 s for M50 and 33.865 s for Current.

### Revisions and retained evidence

The final frozen solver source is `99ef45f`. The fully verified pre-scheduling solver at `9640736` is the coverage rollback point. The [first coverage checkpoint](coverage-checkpoint.json), [final freeze](freeze.json) and versioned trial tables record the exact candidates and profiles. Full raw logs and certificates remain in the local results directory.
