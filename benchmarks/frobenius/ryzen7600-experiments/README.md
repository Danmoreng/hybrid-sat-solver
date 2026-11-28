# Ryzen experiment invocations

These commands come from the recorded run configurations. Each invocation pins the requested logical CPU and records one result per trial. Use the [reproduction guide](../ryzen7600-reproduce.md) to prepare the pinned datasets, build dependencies, and set up the release tools. The [report](../ryzen7600.md) records the measured binary hashes and decisions. The final M42 commands are in the reproduction guide.

The patches below are cumulative against measurement revision `b6a380c46846353855e6857c7ba9d81a47a134ae`. Apply each patch to a separate clean checkout of that revision and build its binary. For example, the M35 patch produces the executable at the `build/ryzen7600-m35/hybrid-sat` path used below. A new toolchain can produce a different binary hash. The historical `kissat` and `frozen` invocations use the transferred artifacts.

| Snapshot | Patch SHA-256 |
|---|---|
| [m35-source.patch](m35-source.patch) | `60eb4469d2a4e2688c0f0e57ed7e5e8a57e2e5b8bcfa3063245cae0c3ab8c35e` |
| [m36-source.patch](m36-source.patch) | `ecb940c49ad740ff00e7cf27c74effedd8990221c0976cbe58eac4a06d7926b4` |
| [m37-source.patch](m37-source.patch) | `905608a5db402a9a620c9007a8a17fea97b55ba5f671130eaa3edb283f30f3e4` |
| [m38-source.patch](m38-source.patch) | `db6387be4e8a41b7b5992f3491f8fd4002496940ae242778226d1c93a66a76b3` |
| [m39-index-source.patch](m39-index-source.patch) | `d89720a977168751ba2a2fbf17f6989058ff04df42f821a2ae07fd29f755d3e1` |
| [m39-source.patch](m39-source.patch) | `3b129ebb947cddbfd87676ead0a97b7f10208bb7dc51c5d6a36a581714041a40` |
| [m40-source.patch](m40-source.patch) | `dffa3be52ba338470024a91df3e3344cf1c09f3dcaa496ce9b69c6308db7ac6f` |
| [m41-source.patch](m41-source.patch) | `d0a26670a98de5a82d19986571fd66558214c89b99f22c222240bdd96d3f690d` |

Start from the root of the results checkout. Choose the available logical CPU before the first run. Use a new output directory for a replay. The runner can resume an existing directory when its configuration matches.

```bash
export SAT_CPU=5
out=results/ryzen7600
bench=(taskset -c "$SAT_CPU" python3 tools/bench/frobenius.py run)
intervals=(taskset -c "$SAT_CPU" python3 tools/bench/frobenius_intervals.py)
```

Generate the applicable [frozen controls](../ryzen7600-reproduce.md) before running them. Derive the M36 partial-coverage control with the command below after `rebuilt-fast`. Regenerate historical shuffled and permuted CNFs with `python3 tools/bench/frobenius_controls.py`. The separate `--word` and `--miter` choices generate M27 and M31 controls. Run `python3 tools/bench/frobenius_fresh.py --rustc /path/to/rustc` for historical fresh AIGs. M35 uses the expanded development CNFs and needs the frozen encoder with the hash in the report. The interval commands read AIGs from the expanded development manifest, and direct development and holdout CNFs use the separate direct manifests.

## M34

```bash
"${bench[@]}" cnf "$out/copied-smoke" 2 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 1 \
  --variant 'frozen build/frobenius-final/hybrid-sat --frobenius=adaptive' \
  --variant 'kissat kissat'

"${bench[@]}" cnf "$out/copied-fast" 2 8 11 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'frozen build/frobenius-final/hybrid-sat --frobenius=adaptive' \
  --variant 'kissat kissat'

"${bench[@]}" cnf "$out/copied-k12" 12 \
  --cpu "$SAT_CPU" --timeout 60 --repetitions 3 \
  --variant 'frozen build/frobenius-final/hybrid-sat --frobenius=adaptive' \
  --variant 'kissat kissat'

"${bench[@]}" cnf "$out/rebuilt-fast" 2 8 11 12 \
  --cpu "$SAT_CPU" --timeout 60 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'kissat kissat'

"${bench[@]}" aig "$out/baseline-frontier-aig" 16 20 21 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 1 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive'

"${bench[@]}" cnf "$out/baseline-frontier-cnf" 16 20 21 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 1 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive'

"${bench[@]}" mixed "$out/baseline-mixed" \
  --cpu "$SAT_CPU" --timeout 30 --repetitions 1 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'kissat kissat'

"${bench[@]}" cnf "$out/m34-same-session" 8 12 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 11 \
  --variant 'frozen build/frobenius-final/hybrid-sat --frobenius=adaptive' \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive'
```

## M35

```bash
"${bench[@]}" aig "$out/m35-aig" 8 12 16 20 21 22 24 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'm35-cap20 build/ryzen7600-m35/hybrid-sat --frobenius=adaptive --packed-max-free=20' \
  --variant 'm35-cap24 build/ryzen7600-m35/hybrid-sat --frobenius=adaptive --packed-max-free=24'

"${bench[@]}" cnf "$out/m35-cnf" 8 12 16 20 21 22 24 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'm35-cap20 build/ryzen7600-m35/hybrid-sat --frobenius=adaptive --packed-max-free=20' \
  --variant 'm35-cap24 build/ryzen7600-m35/hybrid-sat --frobenius=adaptive --packed-max-free=24'

"${bench[@]}" fresh "$out/m35-fresh" d21-early-aig d21-early-cnf d22-early-aig d22-early-cnf d24-middle-aig \
  --cases-file benchmarks/frobenius/ryzen-fresh-development.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'm35-cap20 build/ryzen7600-m35/hybrid-sat --frobenius=adaptive --packed-max-free=20' \
  --variant 'm35-cap24 build/ryzen7600-m35/hybrid-sat --frobenius=adaptive --packed-max-free=24'
```

## M36

```bash
"${bench[@]}" aig "$out/m36-aig" 21 22 24 \
  --cpu "$SAT_CPU" --timeout 18 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'm36-900 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=900' \
  --variant 'm36-2000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=2000' \
  --variant 'm36-5000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000' \
  --variant 'm36-15000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=15000'

"${bench[@]}" cnf "$out/m36-cnf" 21 22 24 \
  --cpu "$SAT_CPU" --timeout 18 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'm36-900 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=900' \
  --variant 'm36-2000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=2000' \
  --variant 'm36-5000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000' \
  --variant 'm36-15000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=15000'

"${bench[@]}" fresh "$out/m36-fresh" d21-middle-aig d22-late-cnf d24-late-aig \
  --cases-file benchmarks/frobenius/ryzen-fresh-direct-development.json \
  --cpu "$SAT_CPU" --timeout 18 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'm36-900 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=900' \
  --variant 'm36-2000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=2000' \
  --variant 'm36-5000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000' \
  --variant 'm36-15000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=15000'

"${bench[@]}" cnf "$out/m36-controls" 8 12 16 20 \
  --cpu "$SAT_CPU" --timeout 18 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'm36-900 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=900' \
  --variant 'm36-2000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=2000' \
  --variant 'm36-5000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000' \
  --variant 'm36-15000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=15000'

python3 benchmarks/frobenius/ryzen7600-experiments/make-partial.py "$out"
"${bench[@]}" cnf "$out/m36-partial" k08-partial \
  --cases-file "$out/m36-partial.json" \
  --cpu "$SAT_CPU" --timeout 18 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'm36-900 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=900' \
  --variant 'm36-2000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=2000' \
  --variant 'm36-5000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000' \
  --variant 'm36-15000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=15000'

"${bench[@]}" mixed "$out/m36-unstructured" tseitin_exp_n60 php_9_8_unsat \
  --cpu "$SAT_CPU" --timeout 18 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'm36-900 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=900' \
  --variant 'm36-2000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=2000' \
  --variant 'm36-5000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000' \
  --variant 'm36-15000 build/ryzen7600-m36/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=15000'
```

## M37

```bash
"${intervals[@]}" "$out/m37-intervals" --binary build/ryzen7600-m37/hybrid-sat \
  --cpu "$SAT_CPU" --repetitions 3 --timeout 10 \
  --assignments 524288 --max-free 24 \
  --public 21 22 24 \
  --kernel wide-grouped --kernel avx2-grouped --kernel avx512-grouped
```

## M38

```bash
"${intervals[@]}" "$out/m38-intervals" --binary build/ryzen7600-m38/hybrid-sat \
  --cpu "$SAT_CPU" --repetitions 3 --timeout 10 \
  --assignments 524288 --max-free 24 \
  --public 16 20 21 22 24 \
  --fresh d16-middle-aig d21-early-aig d22-early-aig d24-late-aig \
  --kernel wide --kernel wide-grouped --kernel avx2 --kernel avx2-grouped --kernel avx512 --kernel avx512-grouped --kernel avx512-ternary-grouped --kernel avx512vl-ternary-grouped

"${intervals[@]}" "$out/m38-tight-intervals" --binary build/ryzen7600-m38/hybrid-sat \
  --cpu "$SAT_CPU" --repetitions 11 --timeout 10 \
  --assignments 524288 --max-free 24 \
  --public 16 24 \
  --fresh d22-early-aig d24-late-aig \
  --kernel avx2-grouped --kernel avx512-grouped --kernel avx512-ternary-grouped

"${bench[@]}" aig "$out/m38-aig" 12 20 21 24 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'same-build-control build/ryzen7600-m38/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000 --packed-kernel=avx2-grouped' \
  --variant 'same-build-candidate build/ryzen7600-m38/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000 --packed-kernel=avx512-grouped'

"${bench[@]}" cnf "$out/m38-cnf" 12 20 21 24 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'same-build-control build/ryzen7600-m38/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000 --packed-kernel=avx2-grouped' \
  --variant 'same-build-candidate build/ryzen7600-m38/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000 --packed-kernel=avx512-grouped' \
  --variant 'same-build-adaptive build/ryzen7600-m38/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000'

"${bench[@]}" fresh "$out/m38-fresh" d21-middle-aig d22-late-aig d24-late-aig d24-late-cnf \
  --cases-file benchmarks/frobenius/ryzen-fresh-direct-development.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'same-build-control build/ryzen7600-m38/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000 --packed-kernel=avx2-grouped' \
  --variant 'same-build-candidate build/ryzen7600-m38/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000 --packed-kernel=avx512-grouped' \
  --variant 'same-build-adaptive build/ryzen7600-m38/hybrid-sat --frobenius=adaptive --packed-max-free=24 --packed-budget-ms=5000'
```

## M39

```bash
"${bench[@]}" cnf "$out/m39-profile" 2 8 12 16 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'separate build/ryzen7600-m39/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --cnf-recovery-index=separate --timing'

"${bench[@]}" cnf "$out/m39-public" 2 8 12 16 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 11 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive --timing' \
  --variant 'separate build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=separate' \
  --variant 'shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=shared' \
  --variant 'keyed build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=keyed' \
  --variant 'keyed-shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=keyed-shared'

"${bench[@]}" cnf "$out/m39-fresh" d08-early-cnf d08-late-cnf d12-early-cnf d12-late-cnf \
  --cases-file benchmarks/frobenius/ryzen-fresh-direct-development.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive --timing' \
  --variant 'separate build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=separate' \
  --variant 'shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=shared' \
  --variant 'keyed build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=keyed' \
  --variant 'keyed-shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=keyed-shared'

"${bench[@]}" cnf "$out/m39-order-controls" k12-shuffled k12-permuted \
  --cases-file benchmarks/frobenius/m26-controls.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive --timing' \
  --variant 'separate build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=separate' \
  --variant 'shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=shared' \
  --variant 'keyed build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=keyed' \
  --variant 'keyed-shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=keyed-shared'

"${bench[@]}" cnf "$out/m39-forced-order" k12-shuffled k12-permuted \
  --cases-file benchmarks/frobenius/m26-controls.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive --timing --cnf-circuit=large' \
  --variant 'separate build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-circuit=large --cnf-recovery-index=separate' \
  --variant 'keyed-shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-circuit=large --cnf-recovery-index=keyed-shared'

"${bench[@]}" cnf "$out/m39-forced-fresh-permuted" d08-early-permuted d12-late-permuted \
  --cases-file benchmarks/frobenius/ryzen-fresh-direct-development.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive --timing --cnf-circuit=large' \
  --variant 'separate build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-circuit=large --cnf-recovery-index=separate' \
  --variant 'keyed-shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-circuit=large --cnf-recovery-index=keyed-shared'

"${bench[@]}" mixed "$out/m39-unstructured" tseitin_exp_n60 php_9_8_unsat \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive --timing' \
  --variant 'separate build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=separate' \
  --variant 'shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=shared' \
  --variant 'keyed build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=keyed' \
  --variant 'keyed-shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --timing --cnf-recovery-index=keyed-shared'

"${bench[@]}" cnf "$out/m39-kissat-pairs" 8 12 \
  --cpu "$SAT_CPU" --timeout 60 --repetitions 3 \
  --variant 'keyed-shared build/ryzen7600-m39-index/hybrid-sat --frobenius=adaptive --packed-kernel=avx2 --cnf-recovery-index=keyed-shared --timing' \
  --variant 'kissat kissat'
```

The automatic reorder control was stopped after four recorded timeouts. The forced-recovery controls then ran to completion.

## M40

```bash
"${intervals[@]}" "$out/m40-intervals" --binary build/ryzen7600-m40/hybrid-sat \
  --cpu "$SAT_CPU" --repetitions 3 --timeout 10 \
  --assignments 524288 --max-free 32 \
  --public 21 22 24 26 28 30 32 \
  --fresh d22-late-aig d24-late-aig \
  --kernel avx2-grouped \
  --compare-fold-parity

"${bench[@]}" cnf "$out/m40-frontier" 21 22 24 \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'plain build/ryzen7600-m40/hybrid-sat --frobenius=adaptive --packed-kernel=avx2-grouped --packed-max-free=24 --packed-budget-ms=5000' \
  --variant 'folded build/ryzen7600-m40/hybrid-sat --frobenius=adaptive --packed-kernel=avx2-grouped --packed-max-free=24 --packed-budget-ms=5000 --packed-fold-parity'

"${bench[@]}" cnf "$out/m40-high" 25 26 28 30 32 \
  --cpu "$SAT_CPU" --timeout 18 --repetitions 1 \
  --variant 'cap24 build/ryzen7600-m40/hybrid-sat --frobenius=adaptive --packed-kernel=avx2-grouped --packed-budget-ms=15000 --packed-max-free=24' \
  --variant 'plain build/ryzen7600-m40/hybrid-sat --frobenius=adaptive --packed-kernel=avx2-grouped --packed-budget-ms=15000 --packed-max-free=32' \
  --variant 'folded build/ryzen7600-m40/hybrid-sat --frobenius=adaptive --packed-kernel=avx2-grouped --packed-budget-ms=15000 --packed-max-free=32 --packed-fold-parity'

"${bench[@]}" cnf "$out/m40-fresh" d22-late-cnf d24-late-cnf \
  --cases-file benchmarks/frobenius/ryzen-fresh-direct-development.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'plain build/ryzen7600-m40/hybrid-sat --frobenius=adaptive --packed-kernel=avx2-grouped --packed-max-free=24 --packed-budget-ms=7000' \
  --variant 'folded build/ryzen7600-m40/hybrid-sat --frobenius=adaptive --packed-kernel=avx2-grouped --packed-max-free=24 --packed-budget-ms=7000 --packed-fold-parity'

"${bench[@]}" cnf "$out/m40-confirm" 26 \
  --cpu "$SAT_CPU" --timeout 18 --repetitions 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'cap24 build/ryzen7600-m40/hybrid-sat --frobenius=adaptive --packed-kernel=avx2-grouped --packed-budget-ms=15000 --packed-max-free=24' \
  --variant 'cap26 build/ryzen7600-m40/hybrid-sat --frobenius=adaptive --packed-kernel=avx2-grouped --packed-budget-ms=15000 --packed-max-free=26'
```

## M41

```bash
"${bench[@]}" mixed "$out/m41-mixed" \
  --cpu "$SAT_CPU" --timeout 30 --repetitions 1 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'same-build-off candidate --frobenius=adaptive' \
  --variant 'ryzen-final candidate --frobenius=ryzen'

"${bench[@]}" cnf "$out/m41-public" \
  --cpu "$SAT_CPU" --timeout 18 --repetitions 1 --stop 3 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'ryzen-final candidate --frobenius=ryzen'

"${bench[@]}" fresh "$out/m41-legacy-fresh" \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 1 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'ryzen-final candidate --frobenius=ryzen'

"${bench[@]}" cnf "$out/m41-legacy-order" k12-shuffled k12-permuted \
  --cases-file benchmarks/frobenius/m26-controls.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 1 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive --cnf-circuit=large' \
  --variant 'ryzen-final candidate --frobenius=ryzen --cnf-circuit=large'

"${bench[@]}" aig "$out/m41-legacy-word" word-rotation word-permutation word-addition word-carry-mutant \
  --cases-file benchmarks/frobenius/m27-controls.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 1 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'ryzen-final candidate --frobenius=ryzen'

"${bench[@]}" mixed "$out/m41-legacy-miter" multiplier-one-counterexample \
  --cases-file benchmarks/frobenius/m31-controls.json \
  --cpu "$SAT_CPU" --timeout 30 --repetitions 1 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'ryzen-final candidate --frobenius=ryzen'

"${bench[@]}" fresh "$out/m41-holdout" \
  --cases-file benchmarks/frobenius/ryzen-fresh-direct-holdout.json \
  --cpu "$SAT_CPU" --timeout 10 --repetitions 1 \
  --variant 'ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive' \
  --variant 'ryzen-final candidate --frobenius=ryzen'
```
