# Post-release performance campaign

## M43 · Frozen baseline and protocol

The local branch `codex/post-release-performance` starts at public revision `748a9e3c6628b2509935d9165dbb70e32515c132`. GCC 16.2.1 built Release and Debug against the pinned local CaDiCaL archives. Release reproduced the historical executable SHA-256 `48667a9dbb54495e2d945afb679b02007976f6c249d2363dabbe548bb651722c`. The separately saved release binary, original build record, and compile commands are under `build/post-release-reference/`. Release and Debug passed all 12 CTest targets, with default sanitizer settings.

Scored SHA runs use CPU 5 on the Ryzen 5 7600. CPU 11 is its SMT sibling. Run variants in fresh processes and rotate order. Use five repeats for short comparisons, eleven for close decisions, and three for expensive confirmations where the schedule permits. Record solver, checker and combined wall time, paired ratios, and peak RSS. Run fixed-assignment intervals separately from solve benchmarks. Local compiler flags, hardware checks, dependency hashes, and reference hashes are in `results/post-release/m43-environment.txt`.

The [development manifest](development.json) freezes 58 representations of 20 source tasks. The [holdout manifest](holdout.json) freezes 25 representations of nine disjoint tasks. Both include SHA witnesses at predeclared positions, independently generated adder/MUX circuits, and UNSAT controls. Variants of the same task stay within one split. All hashes were checked before solver changes. Materialize the data with Rust 1.93.1 and the frozen release encoder. Evaluate the new holdouts after freezing the final candidate.

```bash
python3 tools/bench/frobenius.py prepare
python3 tools/bench/post_release_cases.py --rustc /path/to/rustc-1.93.1
sha256sum benchmarks/frobenius/manifest.json benchmarks/post-release/{development,holdout}.json
```

Timeouts, proof-file limits, checker failures, and skipped trials are recorded separately. For scored suites, every unverified trial contributes twice the solver cap to PAR-2. SHA models require the independent original-input and digest checks. Unsatisfiability requires an independent certificate. The broader comparison uses the [locked M20 input catalog](../performance/m20-confirmation.json).

## M44 · Single-pass binary AIGER reader · Adopted

The binary reader appends validated gates directly in implicit dense-ID order and retains source IDs for certificates. The ASCII reader retains sparse and forward-reference resolution. Tests cover complemented and repeated pins, constants, multiple outputs, truncated and overflowing deltas, invalid symbols, out-of-range outputs, round trips, independent UNSAT checking and arithmetic source certificates. Release and ASan/UBSan each passed 12/12 targets.

The reader-only binary SHA-256 is `fc78854111a8a6b9bd8c9534da159cc2b5681ee409a19febc06b9972334fc211`. Both sides kept `--frobenius=ryzen --copt=rewrite`. All 80 trials verified. SHA trials were checked against the original circuit and digest. Rollback source is `50c91b3` and the measured baseline binary remains frozen.

| AIG | Stock solver, ms | Reader solver, ms | Median paired speedup | Stock → reader peak RSS, KiB |
|---|---:|---:|---:|---:|
| Public 8 bits | 193.276 | 61.136 | 3.186× | 63,780 → 43,120 |
| Public 12 bits | 194.658 | 61.159 | 3.179× | 64,108 → 43,504 |
| Public 16 bits | 209.245 | 75.869 | 2.751× | 59,420 → 42,452 |
| Public 20 bits | 354.318 | 207.114 | 1.716× | 59,560 → 45,156 |
| 12-input adder/MUX, short | 2.804 | 2.755 | 1.018× | 14,716 → 14,716 |
| 12-input adder/MUX, long | 55.098 | 20.110 | 2.740× | 27,860 → 19,516 |
| 18-input adder/MUX, short | 3.781 | 3.608 | 1.050× | 14,716 → 14,716 |
| 18-input adder/MUX, long | 84.819 | 28.403 | 3.057× | 37,588 → 24,920 |

```bash
bench=(taskset -c 5 python3 tools/bench/frobenius.py run)
base='release build/post-release-reference/hybrid-sat --frobenius=ryzen --copt=rewrite'
reader='reader build/post-release-m44/hybrid-sat --frobenius=ryzen --copt=rewrite'
out=results/post-release
"${bench[@]}" aig "$out/m44-reader" 8 12 16 20 --cpu 5 --timeout 10 --repetitions 5 --variant "$base" --variant "$reader"
"${bench[@]}" aig "$out/m44-circuits" adder-mux-{12,18}-{short,long}-aig \
  --cases-file benchmarks/post-release/development.json --cpu 5 --timeout 10 --repetitions 5 \
  --variant "$base" --variant "$reader"
python3 tools/bench/frobenius.py export "$out/m44-trials.csv" "$out/m44-reader" "$out/m44-circuits"
```

The local CSV retains individual runs, checker time, and peak RSS. For public 8 bits, reader times ranged from 60.301 to 71.671 ms and stock times from 191.718 to 232.090 ms. At 12 bits, the ranges were 59.968–62.349 ms and 193.732–194.986 ms, respectively.

## M45 · Automatic rewriting · Opt-in

Use `--frobenius=ryzen --copt=auto` for direct packed AIG solves. The policy chooses rewrite when the query has at least 19 unassigned live inputs and 120,000 live gates. The output cone and input assumptions determine the thresholds. Explicit selections retain precedence. Automatic mode uses rewrite for compile, artifact, proof and miter requests. Use `--timing` to separate reading, query construction, optimization, encoding and packed evaluation.

Five rotated repeats per case on the same binary put automatic mode within 10% of the better forced median on 25 of 26 cases. The median ratio was 1.005. The worst case was the public two-bit input at 16.08 ms versus 14.31 ms with forced rewrite. On the public 18-bit input, automatic mode ran 8.6% slower than forced rewrite. A fresh 18-bit SHA case favored off by 1.20×, as did both 18-input adder/MUX circuits. All 408 comparison and timing trials verified. Release and ASan/UBSan passed 12/12 targets.

| Public AIG | Off (ms) | Rewrite (ms) | Auto (ms) | Paired auto / faster (median and range) |
|---|---:|---:|---:|---:|
| 2 bits | 15.37 | 14.31 | 16.08 | 1.124 [1.065, 1.194] |
| 8 bits | 16.48 | 61.50 | 16.91 | 1.020 [0.975, 1.087] |
| 12 bits | 16.74 | 61.34 | 16.85 | 1.019 [0.987, 1.028] |
| 17 bits | 73.20 | 97.58 | 73.17 | 1.005 [0.993, 1.051] |
| 18 bits | 140.47 | 129.79 | 140.90 | 1.080 [1.032, 1.098] |
| 19 bits | 269.26 | 221.58 | 223.33 | 0.998 [0.994, 1.027] |
| 20 bits | 273.82 | 205.45 | 206.42 | 1.009 [0.974, 1.048] |
| 21 bits | 793.06 | 559.47 | 554.67 | 0.987 [0.980, 1.052] |

In separate 12-bit diagnostic runs, automatic mode spent 3.80 ms reading, 1.75 ms constructing the query, 3.07 ms optimizing, 1.46 ms encoding and 1.78 ms evaluating. Forced rewrite increased optimization to 48.40 ms and reduced evaluation to 1.24 ms. At 20 bits, automatic mode spent 3.81, 1.81, 50.06, 1.21 and 136.29 ms in those phases. Forced off spent 247.26 ms in evaluation.

```bash
python3 tools/bench/frobenius.py run aig results/post-release/m45-repeat \
  2 8 12 14 16 17 18 19 20 21 --cpu 5 --timeout 10 --repetitions 5 \
  --variant 'off candidate --frobenius=ryzen --copt=off' \
  --variant 'rewrite candidate --frobenius=ryzen --copt=rewrite' \
  --variant 'auto candidate --frobenius=ryzen --copt=auto'
```

The measured Release binary SHA-256 was `81d1be76229173b8c7f3897ff6233341a2f24cca8d2de87007eb317762489dd6`. Raw records are in `results/post-release/m45-auto-trials.csv`. The separate forced-only comparison is in `m45-forced-trials.csv`.

## M46 · Compact CNF recovery index · Opt-in

`--cnf-recovery-index=compact` shares one open-addressed index of canonical triples and collects MAJ and MUX candidates in one traversal. AND orientation, majority orientation, MUX orientation and parity orientation still occur in that order. The fast index deduplicates lookups. AND recognition still counts binary clause multiplicity, and coverage still visits every original clause.

The original 12-bit ablation measured 109.95 ms for separate, 88.21 ms for keyed, 105.61 ms for shared and 83.22 ms for keyed-shared. Keyed sorting reduced its diagnostic phase from 26.43 to 5.21 ms. In a separate same-build 12-bit diagnostic, the compact lookup and combined collection took 0.84 and 9.90 ms, with a further 0.23 ms for orientation. The keyed-shared MAJ and MUX phases together took 19.48 ms. Compact coverage, ordering, model reconstruction and original-clause validation took 11.88, 1.95, 0.13 and 0.58 ms, respectively.

| Public CNF | Release solver (ms) | Keyed-shared solver (ms) | Compact solver (ms) | Release / compact checked (ms) | Compact RSS (KiB) |
|---|---:|---:|---:|---:|---:|
| 8 bits | 109.11 | 77.04 | 67.76 | 555.52 / 514.41 | 30,900 |
| 12 bits | 110.54 | 78.01 | 68.52 | 561.27 / 521.32 | 31,400 |
| 16 bits | 124.23 | 91.82 | 80.82 | 576.01 / 536.51 | 28,096 |

On the fresh 12-bit input, the prototype ran in 68.66 ms versus 77.54 ms for keyed-shared. Renaming variables gave 81.90 versus 91.57 ms. The ordinary selector left recovery disabled for the shuffled 12-bit CNF, and all four measured configurations timed out after 6 seconds. Forcing large recovery verified all 15 shuffled-input trials and reduced the keyed-shared median from 96.15 to 86.41 ms. Three general CNF controls verified all 30 trials, including independent proofs for both UNSAT cases.

The historical permuted 21-bit input exposed mutually dependent false MAJ drivers on original inputs 1 and 2. One genuine MAJ output had multiple candidate orientations. Four clauses containing that output were uncovered. After the first order fails, compact mode can try at most four local alternatives for a single ambiguous MAJ and a corresponding two-driver cycle. An alternative requires full original-clause coverage, successful topological ordering and original-CNF validation of the lifted witness. The repaired orientation covered all 286,543 clauses and verified the SHA digest in all five repeats at a 160.45 ms solver median. The separate index timed out in five matched trials at 3 seconds. Other unresolved cycles continue to the complete backend. Release and ASan/UBSan passed 12/12 targets.

```bash
python3 tools/bench/frobenius.py run cnf results/post-release/m46-repeat \
  8 12 16 --cpu 5 --timeout 10 --repetitions 5 \
  --variant 'separate candidate --frobenius=ryzen --cnf-recovery-index=separate' \
  --variant 'keyed candidate --frobenius=ryzen --cnf-recovery-index=keyed' \
  --variant 'shared candidate --frobenius=ryzen --cnf-recovery-index=shared' \
  --variant 'keyed-shared candidate --frobenius=ryzen --cnf-recovery-index=keyed-shared' \
  --variant 'compact candidate --frobenius=ryzen --cnf-recovery-index=compact'
```

The measured final SHA-256 was `ab5de94110ae2e39f5f125f1a78cebceef129bc5e0b569c033c395446db0d60f`. Raw data is in `results/post-release/m46-{index,compact,compact-shuffled-forced,final-trials}.csv`. The diagnostic trace and patch are under the same results directory.

## M47 · Measured frontier search budget · Opt-in

The manual ceiling is 60,000 ms. The search support limit is a separate option. `--packed-budget-mode=fixed` uses the requested ceiling. `--packed-wall-ms=N` specifies the caller's overall solver allowance, measured from command entry. The packed stage reserves at least the larger of 1 second and one quarter of that allowance for fallback. With the supplied allowance, the forecast uses sampled assignments per second, remaining assignments and elapsed planning time. Ordinary profiles retain their existing budget and support defaults.

Three same-core paired repeats on the public CNF ladder reproduced the 27-bit result. The larger-budget variants and the support-only variant used the same executable and compact recovery. The release used its original profile.

| Configuration | 26 bits, solver median (s) | 27 bits, verified | 27 bits, solver median and range (s) | 27 bits, checked median (s) |
|---|---:|---:|---:|---:|
| Release | 11.018 | 0/3 | 75 s cap | — |
| Support only | 9.785 | 0/3 | 75 s cap | — |
| Fixed 60 s | 10.104 | 3/3 | 30.875 [30.307, 31.118] | 31.335 |
| Forecast with 75 s caller allowance | 9.875 | 3/3 | 30.679 [30.398, 31.900] | 31.138 |

Each successful 27-bit trial visited 104,299,008 assignments, including the final SIMD batch. Independent checkers and the SHA digest verified all six answers. The fixed-budget median evaluation time was 30.783 s, or 3.39 million assignments/s. Forecast trials sampled 2.86–2.92 million assignments/s at startup and received a 56.19 s effective packed limit. The support-only trials spent 15 s in packed search, visited about 50.6 million assignments and then entered the complete backend with about 60 s remaining. Peak RSS medians at 27 bits were 109,896 KiB for release, 108,816 KiB for support only, 26,712 KiB with the fixed budget and 28,596 KiB with the forecast budget.

```bash
python3 tools/bench/frobenius.py run cnf results/post-release/m47-repeat \
  26 27 --cpu 5 --timeout 75 --repetitions 3 \
  --variant 'release build/post-release-reference/hybrid-sat --frobenius=ryzen' \
  --variant 'cap-only candidate --frobenius=ryzen --cnf-recovery-index=compact --packed-max-free=27' \
  --variant 'fixed candidate --frobenius=ryzen --cnf-recovery-index=compact --packed-max-free=27 --packed-budget-ms=60000 --packed-budget-mode=fixed' \
  --variant 'forecast candidate --frobenius=ryzen --cnf-recovery-index=compact --packed-max-free=27 --packed-budget-ms=60000 --packed-wall-ms=75000'
```

The measured Release SHA-256 was `c688b9dd91131cde5e41927f1cc8cd5c182233abaa78fc98fab5070400964deb`. Release and ASan/UBSan passed all 12 targets, including budget parsing, the reserved wall allowance and upper-end interval arithmetic. The paired boundary trials are in `results/post-release/m47-budget.csv`.

The development screen assigned each comparison to one physical core and kept its SMT sibling idle. Shards ran concurrently on distinct cores. Use these results for transfer and coverage, separate from the single-core paired medians above.

| Fresh task | Forecast CNF (s) | Forecast AIG (s) | Stock / support-only outcomes |
|---|---:|---:|---|
| 26 bits, early | 2.54 | 2.70 | All verified |
| 27 bits, early | 10.70 | 12.91 | Stock timed out in both formats. Support-only verified both. |
| 27 bits, middle | 21.31 | 22.64 | All timed out |
| 27 bits, late | 36.38 | 36.25 | All timed out |
| 28 bits, early | 15.64 | 19.14 | All timed out |

Both longer-budget variants verified all ten fresh lower-frontier representations. The public 27-bit AIG also verified under both larger budgets, in 34.78 s fixed and 33.95 s forecast. The public 29- and 31-bit tasks and fresh 30-bit middle and 32-bit late tasks timed out in both formats across all 28 sampled configurations. Fixed trials entered the backend about 60.07 s after command entry. Forecast trials entered at 54.00 s, leaving about 18 s of their nominal 72 s allowance. Under the larger budget both profiles still verified the pigeonhole UNSAT control with a proof. The difficult 16-bit SHA UNSAT control timed out with either profile at 30 s. The additional validated coverage justifies opt-in use. Default extension remains unsupported by this screen.

Development records are in `results/post-release/m47-development-{lower,upper}.csv`. The corresponding run directories include exact flags, solver and checker times, fallback diagnostics, outcomes and peak RSS.

## M48 · Native majority and three-input parity · Opt-in

`--packed-fuse=maj3|xor3|both` lowers recognized gates into a separate evaluation plan. The original recovery graph, variable signals, proof and model reconstruction keep their original operations and polarities. The retired intermediate nodes are private to the recovered gates. The same original variables and search order feed each plan.

The CNF diagnostic `--cnf-circuit=large --packed-interval=START:COUNT` requires full original-clause coverage. It reports the original DIMACS input order, assignment count, hit count and mask checksum without attempting a solve. All 200 public fixed-work trials covered 524,288 assignments and included the known SHA witness. Each width matched the unfused plan's input order, single hit and mask checksum. The dense-output native controls matched independent Python fingerprints, including 133,999 hits on the majority/XOR3/MUX graph and its topology-preserving rename and 131,072 on the ripple-adder/MUX graph. Three unrestricted variable permutations selected different independent input bases and were excluded from scored fixed-work comparisons. A standard AIG-to-CNF adder control did not achieve full recovery coverage.

| Public CNF | AVX2 off (M assignments/s) | MAJ3 only | XOR3 only | Both | Paired both / off (median and range) |
|---|---:|---:|---:|---:|---:|
| 21 bits | 3.35 | 4.63 | 3.91 | 6.04 | 1.786 [1.762, 1.833] |
| 24 bits | 3.72 | 4.67 | 4.48 | 6.80 | 1.840 [1.778, 1.918] |
| 26 bits | 3.86 | 5.25 | 3.92 | 6.93 | 1.796 [1.748, 1.846] |
| 28 bits | 3.78 | 4.67 | 4.43 | 6.81 | 1.804 [1.786, 1.849] |
| 32 bits | 3.87 | 5.23 | 4.52 | 6.91 | 1.784 [1.767, 1.849] |

Portable grouped evaluation gained 2.00–2.03× by paired medians. AVX2 with both operations gained 1.68–1.71× across the independently checked native controls. AVX-512 ternary with both operations measured 1.047–1.088× against fused AVX2 at 24, 28 and 32 bits. The narrower AVX-512VL implementation was slower than fused AVX2 at all three widths.

On the public 32-bit CNF, 15.4 thousand MAJ3 and 19.7 thousand XOR3 replacements reduced instructions from roughly 94.9 thousand to 44.4 thousand. Each MAJ3 replaces two AND instructions and a select, removing four logical pin reads and two stores. XOR3 replaces two XOR instructions, removing one read and one store. Scratch fell from about 2,500 to 2,060 slots and plan construction from 5.01 to 2.17 ms. Peak RSS depended on recovery allocation and ranged from about 25 to 28 MiB across these trials. Hardware counters were unavailable.

```bash
python3 tools/bench/frobenius_intervals.py results/post-release/m48-repeat \
  --binary build/release/hybrid-sat --track cnf --cpu 5 --max-free 32 \
  --public 21 24 26 28 32 --public-witness --require-hits \
  --kernel wide-grouped --kernel avx2-grouped \
  --fusion off --fusion maj3 --fusion xor3 --fusion both \
  --assignments 524288 --repetitions 5
python3 tools/bench/post_release_native.py results/post-release/m48-native-inputs
```

Five paired AVX2 runs per width compared two majority identities at 24, 28 and 32 bits. The XOR-based identity achieved 92.6%, 92.8% and 93.0% of the retained OR-based identity's throughput by paired median. All results had identical fingerprints. The OR-based identity is retained.

All 76 cold solver trials verified the original CNF and SHA digest. Each variant evaluated the same number of assignments within a case. The earlier M47 deadline still samples throughput per query, so no unconditional budget increase was needed after fusion.

| Fresh CNF | Off, solver median (s) | MAJ3 only | XOR3 only | Both | Off / both checked medians (s) |
|---|---:|---:|---:|---:|---:|
| 21 bits, early | 0.216 | 0.177 | 0.194 | 0.150 | 0.681 / 0.612 |
| 21 bits, early and renamed | 0.262 | 0.215 | 0.237 | 0.183 | 0.732 / 0.653 |
| 26 bits, early | 2.471 | 1.802 | 2.104 | 1.395 | 2.944 / 1.861 |
| 27 bits, late | 34.036 | 25.285 | 28.947 | 16.970 | 34.50 / 17.44 |
| 28 bits, early | 15.674 | 11.659 | 13.156 | 8.692 | 16.15 / 9.176 |

The 27-bit late case evaluated 114,014,720 assignments and showed a paired solver speedup of 2.006× [1.959, 2.085]. Both fusions improve independent workloads and were kept as an explicit profile setting. Release and ASan/UBSan passed all 12 CTest targets. Tests exercise all input polarities and truth assignments, opposite output assertions, shared fan-out, equal and fixed values, partial words, slot reuse, portable evaluation, hardware paths and proof-capable fallback.

The measured Release SHA-256 was `448c7a7e4ab2e91317f57bbb11a350d21895b220a4f90986e475153442e15849`. Raw interval CSVs are in `results/post-release/m48-{public-intervals,native-intervals,avx512-intervals,aig-control}`. Cold trials are in `m48-cold.csv` and the identity experiment is under `m48-identities/`.
