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
