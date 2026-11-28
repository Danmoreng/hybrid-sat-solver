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
