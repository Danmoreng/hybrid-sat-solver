# Hybrid SAT Solver

The C++20 solver reads plain DIMACS CNF, calls pinned CaDiCaL and prints standard SAT status and witness lines. An optional binary DRAT trace covers the original CNF. The Python harness runs the candidate and upstream baselines on a single CPU, checks models and certificates independently, and keeps raw evidence.

## Build and test

The local reference environment is Linux x86-64 with a recent kernel supporting pidfds. It uses a C/C++20 toolchain, Git, CMake, Ninja, Make, Python 3.10 or later, pkg-config, zlib development files, and GMP development files. The bootstrap can fetch and extract the GMP development archive locally on Debian/Ubuntu when pkg-config cannot find GMP. Source downloads and builds use the pinned commits in [dependencies.lock.json](dependencies.lock.json).

```sh
python3 tools/build_deps.py --jobs 6
cmake --preset release
cmake --build --preset release
cmake --preset debug
cmake --build --preset debug
ctest --preset release -V
ctest --preset debug -V
```

The debug preset instruments the wrapper and its CaDiCaL library with AddressSanitizer and UndefinedBehaviorSanitizer. The reference CLI returns 10 for SAT, 20 for UNSAT, 0 for UNKNOWN, and 2 for input or output errors.

```sh
python3 tools/bench/generate.py
build/release/hybrid-sat --proof build/unsat.drat build/benchmarks/parity-unsat.cnf
.deps/src/drat-trim/drat-trim build/benchmarks/parity-unsat.cnf build/unsat.drat
```

## Run the initial comparison

Select a logical CPU from the current affinity mask. The example uses CPU 3 on the measurement host. Each output directory must be new.

```sh
python3 tools/bench/run.py --suite smoke --config baselines --cpu 3 --repetitions 7 --core-seconds 630 --output results/m01-smoke
python3 tools/bench/run.py --suite smoke-native --config native --cpu 3 --repetitions 5 --core-seconds 20 --output results/m01-native
python3 tools/bench/run.py --suite gauss --config gauss --cpu 3 --core-seconds 2 --output results/m01-gauss-cnf
python3 tools/bench/run.py --suite gauss-native --config gauss --cpu 3 --core-seconds 2 --output results/m01-gauss-native
python3 tools/bench/report.py --run-dir results/m01-smoke
```

The solver budget covers a maximum of 654 core-seconds across these four commands. The smoke solver wall limit is 2 seconds per trial. Validation has its own 60-second limit per answer and contributes separately to the measurement. Each child has an 8 GiB address-space limit and a 128 MiB limit per output file. The runner uses Linux process groups and PID file descriptors to enforce wall limits. CPU and peak memory use `wait4` for the process leader and any children it reaped. The selected CPU's SMT sibling remains under the host scheduler.

The identical-CNF comparison starts each solver on identical bytes and includes process launch, I/O, parsing, solving, proof generation, and witness output. Validation runs afterward. The native lane uses the matching parity sources in CNF-XOR format and has its own report. The Gauss diagnostics use verbose CryptoMiniSat logs and require at least one recorded elimination call.

[The development plan](SAT_SOLVER_DEVELOPMENT_PLAN.md) defines the research milestones. [The first-session prompt](prompts/START_HERE.txt) and [benchmark templates](benchmarks/) preserve the starter specifications. Exact tweet reproduction is disabled while the original executable artifacts are unavailable. The smoke instances are independently generated.
