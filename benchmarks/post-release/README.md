# Post-release performance campaign

## M43 · Frozen baseline and protocol · Adopted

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

## M49 · Specialize packed plans · Opt-in

Grouped SHA plans had about 44,000 instructions in 7,800 operation runs. About 95% of instructions belonged to runs with at least two of the same operation. At most 212 adjacent pairs on each public SHA input could forward a value with no other consumer. All such pairs were AND-to-AND. The synthetic ripple adder had just eight adjacent pairs and almost no runs of repeated operations.

The precompiled AVX2 block experiment dispatched once per operation run and forwarded closed AND pairs through a register. Evaluating two independent 256-bit groups in one traversal improved on one group at a time. Even the faster mode reached only 4.19–4.38 million assignments/s on the public CNFs, against 5.96–6.93 million/s for the regular grouped AVX2 interpreter. The native controls also regressed. Those precompiled blocks were rejected.

Per-circuit code generation uses the existing liveness schedule. The AVX2 experiment compared a whole plan with 256-instruction tiles. Tiling reuses each code segment for the two assignment groups. Folding operands into memory-form operations reduced generated code from about 1.90 MB to 1.70 MB and raised the tiled rate to 10.1–10.4 million assignments/s on the 24-, 28- and 32-bit CNFs. The AVX-512 route uses one full vector and specializes the ternary truth immediate for each gate's pin polarities. The bounded allocation is per query, transitions from writable to executable, and uses the existing interpreter on an unavailable or unusable generated route.

| Public input | Best interpreter (M assignments/s) | AVX2 generated | AVX-512 generated | Paired AVX-512 generated / better interpreter |
|---|---:|---:|---:|---:|
| CNF, 21 bits | 6.12 | 8.54 | 9.80 | 1.611 [1.579, 1.943] |
| CNF, 24 bits | 7.27 | 10.40 | 13.91 | 1.933 [1.907, 2.048] |
| CNF, 26 bits | 7.57 | 10.38 | 16.29 | 2.202 [2.125, 2.263] |
| CNF, 28 bits | 7.08 | 10.16 | 14.21 | 2.012 [1.944, 2.052] |
| CNF, 32 bits | 7.49 | 10.34 | 16.25 | 2.180 [2.131, 2.296] |

The public AIG intervals gained 1.64–1.69× from the AVX-512 route. In the native majority/XOR3/MUX controls it reached 100–102 million assignments/s and matched the independently computed full-domain fingerprints. Its worst regression was the small ripple adder, where it achieved 0.651× the better interpreter. AVX-512 code size was about 1.71 MB for the CNF plans and 3.38 MB for AIG. Code generation took 0.80–1.60 ms on the scored public inputs. The observed setup crossover for the tested SHA shapes was about 10,000–19,000 assignments; the automatic mode conservatively requires an adaptive search with at least 26 free inputs and at least 60,000 original graph nodes. The original profile remains available with code generation off.

The prior operation-block and code generation patches are under `results/post-release/m49-*.patch`. Structure diagnostics are in `m49-structure/`; same-binary interval measurements are in `m49-{blocks,codegen,evex}-*/trials.csv` and the paired operand change is in `m49-operand-folding/`.

| Fresh case | Interpreter (s) | Generated AVX2 (s) | Generated AVX-512 (s) | Interpreter / AVX-512 checked medians (s) |
|---|---:|---:|---:|---:|
| CNF 26-bit early | 1.397 | 1.072 | 0.903 | 1.859 / 1.370 |
| CNF 27-bit late | 15.488 | 11.679 | 6.974 | 15.953 / 7.440 |
| CNF 28-bit early | 8.364 | 6.121 | 4.510 | 8.829 / 4.974 |
| AIG 26-bit early | 2.617 | 1.907 | 1.592 | 2.972 / 1.957 |
| AIG 28-bit early | 18.725 | 13.186 | 11.348 | 19.081 / 11.702 |

All 48 fresh cold trials verified. At 26 bits the two-group precompiled block also verified, with a slower 1.980 s median. The public 29-bit development probe verified with generated AVX-512 in 52.030 s after 506,952,192 assignments. The interpreter and generated AVX2 timed out at 75 s after examining fewer assignments within the same 56.19-second packed limit. In this longer trial, generated AVX-512 averaged 9.77 million assignments/s. The short fixed-work rates above describe isolated intervals.

```bash
python3 tools/bench/frobenius_intervals.py results/post-release/m49-repeat \
  --binary build/release/hybrid-sat --track cnf --cpu 5 --max-free 32 \
  --public 21 24 26 28 32 --public-witness --require-hits --fusion both \
  --kernel avx2-grouped --kernel avx512-ternary-grouped \
  --codegen off --codegen avx2 --codegen avx512 \
  --assignments 524288 --repetitions 5
```

Cold trial rows are in `results/post-release/m49-cold.csv`. The final runtime exposes `--packed-codegen=auto` alongside explicit `avx2` and `avx512` selections.

The final implementation reproduced the fixed-work comparison on all 60 release verification trials. On the same 26-bit interval, automatic mode selected generated AVX-512, generated AVX2 when AVX-512 was disabled, and the portable interpreter when explicitly requested. The four routes matched the same nonempty fingerprint. Automatic mode chose the ordinary interpreter on the 8-bit case. Both full CTest presets passed all 12 targets. The final M49 Release SHA-256 was `81e9133c1ec56d6fea77685cfd2a9b9938337c2a3e1283b947435f0a98664f0d`.

## M50 · Frozen confirmation · Adopted

The frozen candidate was built from `93b0b921abf563e179bf41541880e24794403acd` with GCC 16.2.1 and the pinned Release and sanitizer CaDiCaL libraries. The reference is the published `748a9e3` solver. Clean Release and Debug builds passed all 12 CTest targets under the default ASan/UBSan settings. The [freeze record](freeze.json) pins both executable hashes, the Debug executable, the five input manifests, solver and checker caps, affinity, and the two candidate profiles.

| Binary | SHA-256 |
|---|---|
| Public Release | `48667a9dbb54495e2d945afb679b02007976f6c249d2363dabbe548bb651722c` |
| Candidate Release | `81e9133c1ec56d6fea77685cfd2a9b9938337c2a3e1283b947435f0a98664f0d` |
| Candidate Debug | `fa97692503da554c7790b7ceac7008de9e72cac5fa36b9138e96ae8d2d7fa8e3` |

The public Release uses its historical `--frobenius=ryzen` flags, including the harness's explicit AIG rewrite selection. The candidate adds automatic rewrite on direct AIGs, compact indexing and native fusion on recoverable CNFs, and automatic code generation on eligible large searches. Both SHA profiles opt in to 32 free bits and a 60-second upper bound on the packed stage. The supplied caller limit also reserves fallback time. Ordinary invocations benefit from the AIGER reader and retain their existing profile defaults.

Use the [build and corpus setup](../frobenius/ryzen7600-reproduce.md) and the M43 input generator. Preserve separately built reference and candidate binaries at the paths below. The exact historical Kissat binary is required for the archived comparison alias; a fresh pinned native build can be compared with the separate `kissat-local` alias.

```bash
out=results/post-release
mkdir -p "$out"
cat > "$out/m50-profile.env" <<'PROFILE'
final_binary=build/post-release-m50/release/hybrid-sat
final_aig_flags='--copt=auto --packed-codegen=auto --packed-max-free=32 --packed-budget-ms=60000'
final_cnf_flags='--cnf-recovery-index=compact --packed-fuse=both --packed-codegen=auto --packed-max-free=32 --packed-budget-ms=60000'
final_general_flags='--cnf-recovery-index=compact --packed-fuse=both --packed-codegen=auto'
PROFILE
python3 tools/bench/post_release_competition.py prepare "$out/competition-inputs"
bash tools/bench/post_release_campaign.sh holdouts
bash tools/bench/post_release_campaign.sh public
bash tools/bench/post_release_campaign.sh competition
```

### Holdouts and historical regressions

The new holdout evaluation used one trial per representation and per frozen SHA profile. The candidate verified 24/25 representations and at least one representation of all nine source tasks. It verified every representation of eight tasks. The public Release verified 22/25 representations, at least one of eight tasks and every representation of seven tasks. The candidate newly verified both encodings of the 27-bit task. Both profiles timed out on the shuffled 22-bit CNF. The prefix sample on that encoding left recovery disabled in both runs. Among the 22 jointly verified cases, the candidate won 18 and had a median solver speedup of 1.655×. The independent adder UNSAT proof verified with both profiles.

The candidate verified all 18 historical representations and every representation of their six source tasks. The Release verified 17/18 and every representation of five tasks. The recovered early permuted 21-bit CNF accounts for the difference. The candidate won all 17 jointly verified cases, with a paired solver median speedup of 1.681×. [Holdout and historical trial rows](holdout-trials.csv)

### General CNF budget

The first mixed comparison deliberately applied the SHA frontier budget across the suite. Both profiles verified 29/30 cases. The frontier setting increased the PAR-2 sum from 66.935 to 89.289 seconds. On `sha256_16r_k32`, the Release skipped packed evaluation and verified in 40.35 ms. The candidate examined 908 million assignments for 22.49 seconds, then used about 2.2 ms of backend search. Recovery had identified 7,406 gates and the large-circuit code generator was inactive. In three paired same-binary repeats on CPU 4, removing the frontier override restored a 35.69 ms median, versus 22.522 s with the override. All six models verified.

The [general profile record](freeze-general.json) pins the same candidate executable and its ordinary support and budget limits for the mixed repeat and SAT Competition cases. SHA and the one-time protected holdout evaluation retain the earlier frontier settings. The frontier mixed pilot and its original proof records are preserved separately.

In the matched 30-case repeat, both the Release and general candidate verified 29/30, with 19 SAT witnesses and 10 independent UNSAT proofs each. Only the 64-round 16-bit SHA UNSAT case timed out for both. The PAR-2 sums were 66.923 s for the Release and 66.792 s for the candidate. The general candidate verified the 16-round 32-bit case in 33.70 ms. Across the 29 shared results, the paired median solver speedup was 1.015×. The medians for the original-input check were 37.81 and 37.52 ms, respectively. [Matched public and mixed trial rows](public-trials.csv)

### Public SHA ladders

With the 300-second cap and three-timeout stopping rule, the candidate verified 31/32 CNFs. The Release verified 26/32, timed out on widths 27–29 and skipped 30–32. The candidate attempted every width, timed out only at 32, and won all 26 jointly verified cases with a paired median speedup of 1.635×. The summed CNF PAR-2 scores were 3,619.027 seconds for the Release and 770.209 for the candidate. The 32-bit candidate searched 584,799,232 assignments during its 60-second packed stage and then entered the complete backend.

| Unknown bits | Release CNF, Ryzen 5 7600 (s) | Candidate CNF, Ryzen 5 7600 (s) | Frobenius CNF, Ryzen 9 5950X (s) |
|---:|---:|---:|---:|
| 12 | 0.110 | 0.069 | 0.043 |
| 26 | 11.235 | 3.880 | 2.360 |
| 27 | Timeout | 10.777 | 3.980 |
| 28 | Timeout | 24.635 | 7.010 |
| 29 | Timeout | 51.837 | 15.920 |
| 30 | Skipped | 36.648 | 33.320 |
| 31 | Skipped | 38.059 | 60.890 |
| 32 | Skipped | Timeout | 106.620 |

The Frobenius values are the author's measurements on a Ryzen 9 5950X, using the pinned benchmark revision. The local Release and candidate use the same Ryzen 5 7600 core and identical input bytes. [Published reference table](https://github.com/lukehutch/SAT-benchmarks/blob/96b57c7b7e3ed8261f5b647f6253edf97d0c2528/sha256-64r-nonce-scaling/README.md)

The candidate verified 29/32 direct AIGs, compared with 26/32 for the Release. The candidate verified widths 27, 28 and 30 and timed out at 29, 31 and 32. The Release timed out at 27–29 and skipped 30–32. The candidate was faster on all 26 jointly verified inputs in this run, with a paired median speedup of 6.455×. The two measurements at 22 bits were within 0.1%. Summed AIG PAR-2 was 3,620.606 seconds for the Release and 1,918.720 for the candidate.

| Unknown bits | Release AIG, Ryzen 5 7600 (s) | Candidate AIG, Ryzen 5 7600 (s) | Frobenius AIG, Ryzen 9 5950X (s) |
|---:|---:|---:|---:|
| 12 | 0.198 | 0.0168 | 0.020 |
| 26 | 10.691 | 4.254 | 2.310 |
| 27 | Timeout | 20.111 | 4.020 |
| 28 | Timeout | 30.742 | 8.230 |
| 29 | Timeout | Timeout | 17.520 |
| 30 | Skipped | 57.248 | 30.760 |
| 31 | Skipped | Timeout | 46.230 |
| 32 | Skipped | Timeout | 87.160 |

The 29-, 30- and 31-bit AIGs share the same planted assignment position. In the recorded trials the 29- and 31-bit cases exhausted the 60-second packed budget after about 319 and 327 million assignments. The 30-bit case sustained enough throughput to reach the witness at about 507 million assignments. The figure preserves the gap in verified results.

### Checked time and memory

The medians below use each profile's verified trials. The paired speedups above use only inputs verified by both profiles. Solver, checker and total wall time are measured separately, so their medians need not add up. Peak RSS is for the solver process.

| Suite | Profile | Solver (s) | Checker (s) | Total (s) | Peak RSS (KiB) |
|---|---|---:|---:|---:|---:|
| Public SHA CNF | Release | 0.1140 | 0.4527 | 0.5700 | 31,812 |
| Public SHA CNF | Candidate | 0.0753 | 0.4529 | 0.5355 | 28,016 |
| Public SHA AIG | Release | 0.2026 | 0.3457 | 0.5472 | 59,348 |
| Public SHA AIG | Candidate | 0.0394 | 0.3460 | 0.3855 | 39,152 |
| Mixed CNF | Release | 0.0067 | 0.0378 | 0.0497 | 14,808 |
| Mixed CNF | Candidate | 0.0068 | 0.0375 | 0.0482 | 14,804 |
| New holdouts | Release | 0.1709 | 0.3572 | 0.5746 | 33,106 |
| New holdouts | Candidate | 0.0804 | 0.3603 | 0.5307 | 28,336 |
| Historical regressions | Release | 0.8840 | 0.4687 | 1.2421 | 30,944 |
| Historical regressions | Candidate | 0.6298 | 0.4626 | 1.0829 | 30,298 |

### SAT Competition cases

The 24 original [M20 cases](../performance/m20-confirmation.json) ran with a 300-second solver limit, a separate 300-second checker limit, and a 1 GiB proof-file cap. Each release/candidate pair used the same DIMACS bytes, proof configuration and pinned physical core. Six distinct physical cores processed separate pairs, with variant order rotated.

| Profile | Verified | Solver timeouts | Proof-file limits | Checker timeouts | PAR-2 sum (s) |
|---|---:|---:|---:|---:|---:|
| Release | 10/24 | 5 | 9 | 0 | 8,948.038 |
| Candidate | 10/24 | 5 | 9 | 0 | 8,925.027 |

Both profiles verified the same seven SAT instances and three UNSAT instances. The original-input checkers accepted every submitted witness, and independent proof checkers accepted all six UNSAT certificates. The trial audit checked all 48 formula and executable identities and the hashes of the six retained certificates. Both profiles reached exactly 1,073,741,824 proof bytes on cases 030, 039, 057, 082, 112, 140, 174, 279 and 381, and reached the solver time limit on cases 009, 060, 067, 139 and 148. [Competition trial rows](competition-trials.csv)

| Profile | Median solver (s) | Median checker (s) | Median total (s) | Median peak RSS (KiB) |
|---|---:|---:|---:|---:|
| Release | 21.1138 | 0.3989 | 33.5731 | 35,800 |
| Candidate | 20.9703 | 0.2672 | 33.5067 | 35,870 |

The paired median solver speedup was 1.001×. Case 029 was the largest gain, from 245.18 to 220.42 seconds. Case 218 was the largest slowdown, about 1.4%. The broader sample had identical verified coverage and essentially unchanged median paired solver time.

### Local Kissat and CryptoMiniSat comparison

Three fresh rotated repeats used identical CNFs, one Ryzen 5 7600 core and the 300-second cap. All 24 answers verified both the original CNF and the SHA digest. The full chart uses the archived 32-case and mixed-suite Kissat and CryptoMiniSat series on the same host and logical CPU. [Fresh comparison rows](comparator-trials.csv) · [Archived Ryzen report](../frobenius/ryzen7600.md)

| Public CNF | Release median (s) | Candidate median (s) | Kissat 4.0.4 median (s) | CryptoMiniSat 5.18.0 median (s) |
|---|---:|---:|---:|---:|
| 4 bits | 0.107817 | 0.067265 | 0.235916 | 8.627655 |
| 8 bits | 0.109228 | 0.066883 | 0.598164 | 46.253752 |

The fresh Kissat binary SHA-256 was `e658ce25335648bf48f86cea7bedea27652c1182f2409b882204e0de2f96111a`. The CryptoMiniSat binary SHA-256 was `1c9d0390881f4aea4e227c984e50d2c2e2e382c2595cc45f40a54871fd6dcf5d`.

The English overview uses the latest matched mixed result, the frozen public SHA ladders, and the pinned local and published comparison series. [PNG](ryzen7600-post-release.png) · [SVG](ryzen7600-post-release.svg)

```bash
figure=benchmarks/post-release/ryzen7600-post-release
python3 tools/bench/ryzen_benchmark_chart.py "$figure.svg" --post-release benchmarks/post-release/public-trials.csv
rsvg-convert --width 2712 --output "$figure.png" "$figure.svg"
```

### Candidate and rollback

The candidate is on `codex/post-release-performance`. The [candidate freeze](freeze.json) pins the exact source revision and binary. Return to `748a9e3` for the published solver or use the preceding source revision to isolate any individual change.

| Milestone | Decision | Change | Previous source |
|---|---|---|---|
| M43 | Adopted | `50c91b3` | `748a9e3` |
| M44 | Adopted | `37020e7` | `50c91b3` |
| M45 | Opt-in | `7148424` | `37020e7` |
| M46 | Opt-in | `88e2d9b` | `7148424` |
| M47 | Opt-in | `9d5b41c` | `88e2d9b` |
| M48 | Opt-in | `6b2e5be` | `cd3d8a2` |
| M49 | Opt-in | `d793bcf` | `6b2e5be` |
| M50 | Adopted | `a44eecc`, `161a8b6` | `93b0b92` |

The next performance experiment should measure equally sized fixed-work intervals throughout several 29–32-bit searches. Compare the generated and interpreted kernels on each interval, with instruction-cache misses, generated code size and effective core frequency. This can explain why long runs fall below the short-interval throughput and why the 29- and 31-bit AIGs ran slower than the 30-bit AIG at the same witness position. Use those measurements to test a SHA-specific time allowance with a preserved fallback reserve. The mixed-suite pilot already measured the cost of applying the larger allowance broadly.
