# Reproduce the Ryzen 7600 benchmarks

The [benchmark report](ryzen7600.md) records the measured revisions, compiler tools, flags, and SHA-256 hashes. All scored Ryzen solver and verifier runs were pinned to CPU 5. Use `lscpu -e=CPU,CORE,SOCKET,ONLINE` and `thread_siblings_list` in sysfs to choose an available logical CPU and keep its SMT sibling idle for paired measurements.

## Verified comparison from a fresh checkout

Run from the checkout root in Bash on Linux x86-64. Install the prerequisites in the [build guide](../../README.md#build-and-test). The partial clone supplies pinned inputs. The benchmark runner reads compressed Git blobs and verifies their identities against the [manifest](manifest.json).

```bash
export SAT_CPU=5  # Replace with an available logical CPU.
upstream_commit=96b57c7b7e3ed8261f5b647f6253edf97d0c2528
mkdir -p .deps
git clone --filter=blob:none --no-checkout --depth 1 \
  https://github.com/lukehutch/SAT-benchmarks.git .deps/lukehutch-SAT-benchmarks
git -C .deps/lukehutch-SAT-benchmarks fetch --filter=blob:none --depth 1 origin "$upstream_commit"
python3 tools/bench/frobenius.py prepare

python3 tools/build_deps.py --jobs 6 --cms-dynamic
cmake --preset release
cmake --build --preset release --parallel 6
ctest --preset release
cmake --preset debug -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
cmake --build --preset debug --parallel 6
ctest --preset debug
```

`--cms-dynamic` uses the installed GMP and zlib libraries for CryptoMiniSat. Debug instruments the solver and its CaDiCaL library with AddressSanitizer and UndefinedBehaviorSanitizer. During the original Ryzen sandboxed build and test, `ASAN_OPTIONS=detect_leaks=0` was needed for the sanitizer dependency and Debug test. Run with the default sanitizer options on an unrestricted host.

```bash
out=results/ryzen7600-repro
winner='ryzen-final candidate --frobenius=ryzen'
kissat_local='kissat-local kissat-local'
bench=(taskset -c "$SAT_CPU" python3 tools/bench/frobenius.py run)

"${bench[@]}" cnf "$out/cnf" 8 12 --cpu "$SAT_CPU" --timeout 60 --repetitions 3 \
  --variant "$winner" --variant "$kissat_local"
"${bench[@]}" aig "$out/aig" 20 21 24 --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
  --variant "$winner"
python3 tools/bench/frobenius.py export "$out/trials.csv" "$out/cnf" "$out/aig"
python3 tools/bench/frobenius_ryzen_summary.py "$out/trials.csv" --against kissat-local
```

The runner checks SAT models against the original CNF or AIG and recomputes the SHA digest. The mixed suite independently verifies UNSAT certificates. Reports show solver, verification, and combined time. The `kissat-local` alias uses the pinned native build verified against the dependency build record. Use it for a fresh comparison and record its binary hash. The historical Ryzen campaign used the transferred Kissat binary.

For fresh controls, provide Rust 1.93.1 and use the same circuit encoder as the data manifest. The two commands select disjoint input sets.

```bash
python3 tools/bench/frobenius_fresh.py --ryzen development --cnf-layout direct --rustc /path/to/rustc
python3 tools/bench/frobenius_fresh.py --ryzen holdout --cnf-layout direct --rustc /path/to/rustc
```

## Full final series

For an exact replay, use the frozen candidate and Ryzen baseline binaries with the hashes in the report. The historical `kissat` alias checks the transferred Kissat 4.0.4 at `build/frobenius-reference/kissat` against the pinned hash. If only a source checkout is available, use `kissat-local` in a fresh run, with the same limits and input bytes, and record it as a separate build.

The Ryzen baseline was built from measurement revision `b6a380c46846353855e6857c7ba9d81a47a134ae`. In this checkout the same source tree is at `b6a380c46846353855e6857c7ba9d81a47a134ae`. The [revision mapping](../../docs/benchmark-source-revisions.csv) resolves historical IDs in the reports and trial exports. Rebuild it in a separate checkout using the pinned CaDiCaL library and record the resulting hash. Put its executable under `build/ryzen7600-baseline/hybrid-sat` and retain the build record and `compile_commands.json` beside it.

```bash
out=results/ryzen7600-final
base='ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive'
kissat='kissat kissat'
sha256sum build/release/hybrid-sat build/ryzen7600-baseline/hybrid-sat
"${bench[@]}" mixed "$out/mixed" --cpu "$SAT_CPU" --timeout 30 --repetitions 1 \
  --variant "$winner" --variant "$kissat"
"${bench[@]}" cnf "$out/cnf" --cpu "$SAT_CPU" --timeout 300 --repetitions 1 --stop 3 \
  --variant "$base" --variant "$winner" --variant "$kissat"
"${bench[@]}" aig "$out/aig" --cpu "$SAT_CPU" --timeout 300 --repetitions 1 --stop 3 \
  --variant "$base" --variant "$winner"
python3 tools/bench/frobenius.py export "$out/final-trials.csv" "$out/mixed" "$out/cnf" "$out/aig"
python3 tools/bench/frobenius_ryzen_summary.py "$out/final-trials.csv" --against ryzen-base --against kissat
```

Repeat the same command in the same output directory to resume. SHA variants skip higher widths after three consecutive timeouts. SHA timeouts and rule-skipped cases contribute 600 s to PAR-2. Mixed-suite timeouts contribute 60 s. An interrupted attempt with no result record is retried on resumption.

## CryptoMiniSat extension and README figure

Build CryptoMiniSat 5.18.0 from the dependency lock with `tools/build_deps.py`. The runner's `cryptominisat` alias checks the local executable against the dependency build record. It runs one thread with seed 0 from the original CNF. SHA uses model and digest checks. The mixed suite requests a binary XLRUP proof and checks each UNSAT certificate with the pinned verifier. The shared 1 GiB output-file cap can end a run before 30 s. The mixed report records a proof-size limit separately from a timeout and charges the same PAR-2 penalty for each unverified result.

```bash
cms='cryptominisat cryptominisat'
"${bench[@]}" cnf "$out/cms-full-cnf" --cpu "$SAT_CPU" --timeout 300 --repetitions 1 --stop 3 --variant "$cms"
"${bench[@]}" mixed "$out/cms-full-mixed" --cpu "$SAT_CPU" --timeout 30 --repetitions 1 --variant "$cms"
python3 tools/bench/frobenius.py export "$out/cms-trials.csv" "$out/cms-full-cnf" "$out/cms-full-mixed"
```

Render the figure from the checked-in trials and pinned reference values with Python 3.10 or later. The SVG renderer is only needed to update the README's PNG.

```bash
figure=benchmarks/frobenius/ryzen7600-benchmarks
python3 tools/bench/ryzen_benchmark_chart.py "$figure.svg"
rsvg-convert --width 2712 --output "$figure.png" "$figure.svg"
```
