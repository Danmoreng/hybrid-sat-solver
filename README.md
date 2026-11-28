# Hybrid SAT Solver

The C++20 solver reads plain DIMACS CNF, calls pinned CaDiCaL and prints standard SAT status and witness lines. An optional binary DRAT trace covers the original CNF. The Python harness runs the candidate and upstream baselines on a single CPU, checks models and certificates independently, and keeps raw evidence.

## Benchmarks

The current frontier profile verified **32/32 SHA-256 CNFs and 32/32 direct AIGs** on one Ryzen 5 7600 core. At 32 unknown bits, CNF went from 149.07 to **67.96 seconds (2.19× faster)** and AIG went from 144.69 to **70.24 seconds (2.06× faster)** compared with M56. Independent checks verified every solution against its original input and SHA-256 digest.

[![Four benchmark panels showing Current, Kissat, CryptoMiniSat, and the published Frobenius reference. Current solves the 32-bit cases in 68.0 seconds for CNF and 70.2 seconds for AIG.](benchmarks/gemini-followup/ryzen7600-current.png)](benchmarks/gemini-followup/ryzen7600-current.svg)

The same-host comparisons use identical inputs on the Ryzen 5 7600. Published Frobenius reference measurements use a Ryzen 9 5950X. Current and M56 each verified 29 of 30 mixed CNF inputs.

[Current results and reproduction commands](benchmarks/gemini-followup/README.md) · [Current per-case measurements](benchmarks/gemini-followup/confirmation.csv) · [M56 report](benchmarks/frontier32/README.md) · [Benchmark source revisions](docs/benchmark-source-revisions.csv)

## Build and test

The local reference environment is Linux x86-64 with a recent kernel supporting pidfds. It uses a C/C++20 toolchain, Git, CMake, Ninja, Make, Python 3.10 or later, pkg-config, and the OpenSSL, zlib, and GMP development files. The bootstrap can fetch and extract the GMP development archive locally on Debian/Ubuntu when pkg-config cannot find GMP. Source downloads and builds use the pinned commits in [dependencies.lock.json](dependencies.lock.json).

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

## Optional XOR reasoning

The default mode is `--xor=off`. Use `extract` for detection alone, `root` for decision-level-zero Gaussian elimination, `rebuild` for search-time rebuilding, `trail` for incrementally projected rows with rollback, or experimental `pivot` for reversible updates to a reduced basis. Use `pivot-sparse` to force a column index or `pivot-auto` to select it by measured density. Search-time propagation uses CaDiCaL's external interface. Native CNF-XOR input is enabled with `--native-xor`. Its `x` lines assert odd parity of the signed literals. The CLI supports repeated `--assume LIT` options for a single scoped query.

For a CNF with no algebra or assumptions, `--proof` continues to write binary DRAT by default. XOR modes, native input and scoped queries write an input-bound XLRUP certificate when `--proof` is supplied. Plain CNF can opt into that format with `--proof-format=xor`. Give the verifier the original input and the same `--native-xor` and `--assume` arguments as the solver.

```sh
python3 tools/bench/generate.py
build/release/hybrid-sat --xor=root --proof build/affine.xor build/benchmarks/affine72-unsat.cnf
python3 tools/validate/xor_certificate.py --cake .deps/src/frat-xor/cake_xlrup/cake_xlrup build/benchmarks/affine72-unsat.cnf build/affine.xor
```

On the measurement host, the following two runs have a combined solver bound of 854 core-seconds. Choose an available CPU and new output directories when rerunning.

```sh
python3 tools/bench/run.py --suite xor --config xor --cpu 3 --repetitions 5 --core-seconds 630 --output results/m35-cnf
python3 tools/bench/run.py --suite xor-native --config xor-native --cpu 3 --repetitions 4 --core-seconds 224 --output results/m35-native
python3 tools/bench/report.py --run-dir results/m35-cnf
python3 tools/bench/report.py --run-dir results/m35-native
```

[The XOR experiment specification](docs/m3-m5-experiment.md) defines the hypotheses, controls and promotion criteria. [The M3–M5 report](docs/m3-m5-results.md) contains the measured comparison and correctness evidence.

## Combinational circuits

`--aiger` accepts combinational ASCII `.aag` and binary `.aig`, including complemented edges, sparse ASCII IDs and reordered acyclic AND definitions. Latches and nonzero property sections are rejected. Inputs and outputs are matched by their order in the file. Repeated `--expect INDEX=BIT` flags assert zero-based outputs. `--miter RIGHT` asks whether any outputs differ for a shared input. Repeated `--assume LIT` flags restrict the one-based primary inputs. A SAT witness contains exactly those primary inputs.

The `--copt` profiles are `off`, `hash`, `rewrite`, `sweep` and `auto`. With `--frobenius=ryzen --copt=auto`, ordinary packed AIG solving chooses based on the live output cone and free inputs. Automatic mode uses rewrite for compilation, artifacts, miters and proofs. The off profile still limits the encoding to the asserted output cone. All modes accept `--emit-view`, `--emit-aig` and `--emit-cnf` to preserve intermediate representations. Use `--compile-only` with an output artifact to stop after translation.

```sh
build/release/hybrid-sat --aiger --copt=rewrite --miter right.aag \
    --emit-view build/query.hc --emit-cnf build/query.cnf --proof build/query.drat left.aag
python3 tools/validate/circuit.py left.aag --miter right.aag \
    --view build/query.hc --cnf build/query.cnf --proof build/query.drat \
    --cadical .deps/src/cadical/build/cadical --drat .deps/src/drat-trim/drat-trim
python3 tools/bench/circuit_run.py --cpu 3 --repetitions 4 --core-seconds 320 --output results/m2-circuits
```

SAT validation takes the original query and `--witness FILE`. For UNSAT the checker reconstructs the exact gate clauses and verifies a separate proof of equivalence between the emitted query and the original source query. It also checks the solver certificate against the emitted CNF. ABC is built from the same dependency lockfile and participates in the source-pipeline comparison.

## Boolean polynomials

`--anf-input` reads a native ANF system with one polynomial equal to zero per line. Variables `x0` and `x(0)` both map to primary input 1 in solver output and `--assume`. Multiplication, addition and the constants 0 and 1 are supported. The solver shares identical products and keeps every equation in the complete encoding.

Use `--anf=elimlin` with native ANF or AIGER. The optional pass derives short affine consequences from bounded row addition, product implications and substitution. A native ANF certificate validator independently replays these operations. When solving AIGER, the original-circuit validator can instead check the full emitted query with its semantic bridge.

On native ANF input, `--anf=factor` encodes recognized products of two disjoint affine factors as a disjunction of their zero cases. Save the factor derivation with `--emit-anf-trace FILE` for independent checking.

```sh
build/release/hybrid-sat --anf-input --anf=elimlin --xor=root --emit-view build/query.hc \
    --emit-anf-trace build/query.trace --emit-cnf build/query.cnf --proof build/query.proof input.anf
python3 tools/validate/anf.py input.anf --view build/query.hc --trace build/query.trace \
    --cnf build/query.cnf --proof build/query.proof --drat .deps/src/drat-trim/drat-trim \
    --cake .deps/src/frat-xor/cake_xlrup/cake_xlrup
python3 tools/bench/anf_run.py --experiment m6 --cpu 3 --repetitions 4 --core-seconds 320 --output results/m6-anf
```

The optional `--anf=xl2` and `--anf=xl3` modes multiply selected equations inside bounded cones. The `--anf=gb-graded` and `--anf=gb-lex` modes use bounded local S-polynomial and Boolean field-pair reductions. They add only checked affine consequences and use the same trace checker as ElimLin.

```sh
python3 tools/bench/anf_run.py --experiment m7 --cpu 3 --repetitions 3 --core-seconds 336 --output results/m7-nonlinear
```

## Signed cardinality constraints

Use `--card-input` with a `p card VARIABLES CONSTRAINTS` header. Each following line has a relation (`<=`, `>=` or `=`), a signed 64-bit bound and a list of one-based signed literals terminated by 0. Repeated literals are counted with multiplicity. `--card=sequential|totalizer|network|bdd|binary` chooses the complete encoding. Sequential is the default for this source format.

```sh
build/release/hybrid-sat --card-input --card=totalizer --emit-view build/card.hc \
    --emit-cnf build/card.cnf --proof build/card.drat query.card
python3 tools/validate/cardinality.py query.card --view build/card.hc --cnf build/card.cnf \
    --proof build/card.drat --cadical .deps/src/cadical/build/cadical --drat .deps/src/drat-trim/drat-trim
python3 tools/bench/cardinality_run.py --cpu 3 --repetitions 4 --core-seconds 384 --output results/m8-cardinality
```

## Exact components

`--decompose=exact` forms connected components from every clause, native XOR row and assumption. Pure 2-SAT, Horn and affine components use specialized algorithms. `--decompose=symbolic` also tries a bounded ordered BDD for eligible small mixed components. Other components use the complete backend. SAT models are reconstructed on the original variable IDs.

`--decompose=separator` first tries conditioning on one verified structural separator in a connected query. The component checker validates both values of that variable for an UNSAT branch certificate.

`--decompose=cached` reuses verified SAT models for exactly matching compact components within the same query.

`--decompose=frontier` tries a bounded Boolean dynamic program in local variable order. The independent component checker verifies a frontier contradiction by reverse elimination.

`--decompose=symmetry` tests a bounded set of signed exchanges on plain CNF and adds lexicographic constraints for verified disjoint pairs. Its checker verifies the permutations and the strengthened query's proof.

`--decompose=abstraction` tries a source-row relaxation, checks lifted SAT candidates against the complete query and adds violated original rows. Any final UNSAT subset proof uses the existing component checker.

`--decompose=cubes` uses bounded lookahead to select two Boolean cut variables and solves their four conditioned assignments on one core. For UNSAT the component checker verifies the complete tree and all residual proofs.

For certified UNSAT with decomposition, the proof may be a component bundle. It binds the original bytes and assumption list and identifies the selected original rows and their variable map. The component checker also accepts ordinary monolithic DRAT or hybrid XLRUP output in its matching source scope.

```sh
build/release/hybrid-sat --native-xor --decompose=exact --proof build/component.proof query.xnf
python3 tools/validate/component.py query.xnf --native-xor --proof build/component.proof \
    --drat .deps/src/drat-trim/drat-trim --cake .deps/src/frat-xor/cake_xlrup/cake_xlrup
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite components --config components --cpu 3 --repetitions 4 --core-seconds 336 --output results/m9-components
python3 tools/bench/run.py --suite components-native --config components-native --cpu 3 --repetitions 4 --core-seconds 120 --output results/m9-components-native
```

## Adaptive selection

`--policy=adaptive` samples clause structure and uses native row types to choose parity and decomposition. The comparison modes are `off`, `fixed` (root parity) and `always` (trail parity with symbolic components). Explicit `--xor` or `--decompose` flags override the corresponding choice. The solver logs the decision and selector time to standard error. Use the component checker for certified UNSAT under any policy.

```sh
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite policy --config policy --cpu 3 --repetitions 4 --core-seconds 432 --output results/m10-policy
python3 tools/bench/run.py --suite policy-native --config policy-native --cpu 3 --repetitions 4 --core-seconds 280 --output results/m10-policy-native
```

## Frozen evaluation

The [M12 report](docs/m12-results.md) compares the standard release, adaptive profile and pinned baselines on identical CNF, original circuit and native XOR inputs, and fresh GF(2) kernels. It includes the 30-case analogue and a deterministic official SAT Competition sample. The [reproduction protocol](docs/m12-reproduce.md) gives the rebuild and evaluation commands, and the [portable trial tables](docs/m12-data/README.md) preserve all outcomes.

The larger public comparison includes a [30-second development baseline](docs/public-benchmark-results.md) and a [45-second held-out evaluation](docs/public-confirmation-results.md) with measured solver and checker outcomes. The [experiment index](docs/follow-up-evidence.md) links each follow-up and records its applicable scope.

The M13–M20 evaluation includes arithmetic equivalence, circuit recovery, and specialist scheduling. Its experiment reports include the verified baseline, structured comparisons and the 300-second public confirmation. [Performance measurement protocol](docs/performance-protocol.md)

### Proof format selection

`--policy=adaptive --proof-format=auto` writes binary DRAT for an unscoped clausal query when the effective policy selects pure CDCL. It uses certified hybrid output for XOR or scoped DIMACS and supports decomposition proof bundles. The component checker accepts each of these formats. `--cdcl-chrono=backend` and `--cdcl-chrono=off` expose separate controls for the proof-format ablation. Search-time XOR propagation retains its stack-compatible backtracking.

With root or trail XOR reasoning, `--xor-split=root` tries bounded overlapping root blocks on oversized connected components. All original rows keep their complete encoding.

Use `--proof-format=xor-binary` for the compact hybrid XLRUP codec or `--proof-format=auto-binary` to combine that codec with automatic DRAT selection. The same checker accepts both hybrid versions.

The measured combined structured profile is `--policy=adaptive-pivot --proof-format=auto-binary --xor-split=root --cdcl-chrono=backend`.

`--branching=algebraic` allows bounded early decisions on active observed parity variables when a trail-based XOR mode is in use. Conventional CDCL makes the remaining decisions.

`--local-search=initial-small` and `--local-search=initial-large` try one initial CaDiCaL DDFW round before ordinary solving. The `backend` and `disabled` settings provide controls for the backend walk schedule.

`--local-search=adaptive` uses the smaller initial walk on plain 3-CNF with 128–2,048 variables and 3.8–5.0 clauses per variable when XOR reasoning is off.

## Weighted pseudo-Boolean input

`--pb-input` accepts `p pb VARIABLES CONSTRAINTS`, followed by rows such as `>= 7 5:1 3:-2 0`. Each term is a positive coefficient and a one-based signed literal. The sum of coefficients per row must fit signed 64-bit range. Bounds are signed 64-bit integers. Repeated terms are counted exactly.

`--pb=slack` derives bounded weighted interval consequences before building the complete query. Use `--emit-pb-trace FILE` together with the usual view, CNF and proof outputs. The independent checker is `tools/validate/pb.py`. It checks SAT by integer arithmetic and can verify the trace and a source-to-CNF proof bridge for UNSAT.

`--pb=carry` adds independently replayable binary consequences from the exact signed five-term full-adder relation.

`--pb=cuts` tries a bounded combination of two rounded original inequalities after slack. Its contradiction trace names both source rows and the checker recomputes the cut with exact integers.

## Disjunctions of parity equations

`--xnf-input` reads an XNF header followed by one disjunction per line, ending in `0`. An atom such as `1+2+3` asserts odd parity. A leading minus sign asserts even parity. The default `--xnf=shared` uses one Boolean definition per parity support. `--xnf=separate` encodes each occurrence afresh. `--xnf=resolve` adds bounded complementary-atom resolvents.

For a checked resolution run, save `--emit-xnf-trace FILE` together with the usual view, CNF and proof. The source checker is `tools/validate/xnf.py`. It evaluates original SAT assignments and replays the resolution and reification before checking an UNSAT proof.

## Small circuit queries and CNF counting contradictions

Ordinary AIGER solving enables `--packed=auto`. Once the requested circuit artifacts have been produced, it evaluates batches of 64 primary assignments through the optimized query graph. AIGER input assumptions fix the corresponding lanes. The pass considers at most 17 remaining input bits, 100,000 nodes and 12 million node visits. It returns a complete primary-input witness on a hit. Exhaustion continues to the normal solver and UNSAT proof path. Use `--packed=off` for an ablation. Explicit XOR, decomposition, selection and hybrid certificate profiles retain their original circuit search.

Plain DIMACS solving enables `--counting=auto` for bounded rectangular allocation formulas. The recognizer checks disjoint positive demand clauses and every binary exclusion needed to establish the capacity of each group. A detected contradiction can emit a binary DRAT proof for the original CNF through the ordinary `--proof` option. The recognizer covers two through 24 groups, exactly one excess demand, at most 4,096 declared variables and 100,000 literal-stream entries. Other shapes continue into the selected backend. Use `--counting=off` for an ablation. Scoped or hybrid-certificate runs retain their existing proof routes.

Reproduce the matched comparisons with a saved pre-change Release executable and a freshly built candidate. The output directory for each run must be new.

```sh
python3 tools/bench/structure_compare.py --old /path/to/old/hybrid-sat --cpu 1 --output results/structure-target-repeat
python3 tools/bench/structure_compare.py --old /path/to/old/hybrid-sat --cpu 1 --output results/structure-abc-repeat --abc-only
python3 tools/bench/structure_compare.py --old /path/to/old/hybrid-sat --cpu 4 --output results/structure-analogue-repeat --analogue-manifest results/m12/analogue/instances.json
python3 tools/bench/structure_compare.py --old /path/to/old/hybrid-sat --cpu 2 --output results/structure-public-repeat --public
```

The public replay runs sequentially on the specified CPU. In the original public run each case had a fixed CPU and separate cases ran concurrently. [Per-trial measurements](docs/structure-trials.csv) · [Public input identities](benchmarks/structure-public.json) · [Reported Frobenius table](benchmarks/frobenius-reported-ms.csv)

### Measured results

The pre-change executable has SHA-256 `984b7bfdeed3d85402191b732e6b381eddf9e945be3cbe047203506350bd75b6`. The two changes are in commits `9bf121b` and `4e3dd14`. The measured executable has SHA-256 `5c4609634f7abf0c5bbc15309eca75196eaf33133df027074429de7507ac463d`. Release and ASan/UBSan passed all 12 test targets. Each table cell below is a median of three single-core runs on the i7-8750H. Solver time includes startup and requested witness, proof and intermediate file output. Validation ran separately. The ABC reference compiles the same query, optimizes its AIG with ABC and solves with the pre-change backend.

| Fresh input | Prior release | Current release | Reference | Current solve plus independent check |
| --- | ---: | ---: | ---: | ---: |
| 4 rounds, 17 free input bits, seed 2411 | 15,739 ms | 27.92 ms | ABC pipeline 5,836 ms | 115.83 ms |
| 4 rounds, 17 free input bits, seed 2423 | 11,183 ms | 26.01 ms | ABC pipeline 9,921 ms | 108.79 ms |
| 9 demands, 8 groups, shuffled CNF | 600.60 ms | 4.54 ms | Kissat 319.35 ms | 141.92 ms |
| Same dimensions, one missing exclusion, SAT | 11.66 ms | 12.19 ms | Kissat 7.26 ms | 69.95 ms |

On the 30-case identical-CNF analogue every profile verified all 30 cases in each repetition. The sum of per-case medians fell from 14.341 to 13.794 seconds. Kissat took 8.398 seconds. The circuit SAT shortcut needs the original AIGER input. The four-round CNF alone took 13.009 seconds with the new binary.

On the four additional SAT Competition inputs, each profile ran once per input with a 60-second solver cap and 180-second checker cap. All three profiles verified the same SAT answer and reached the solver cap on the other three. Verified PAR-2 sums were 361.413 seconds for the prior build, 361.281 for the new build and 360.440 for Kissat. This small sample measures coverage on four previously unused formulas. It has too few completed trials to rank general SAT performance.

Across the four lanes there were 336 independently verified answers and nine timeouts in 345 trials. The public input lock records the archive and original DIMACS hashes. The Frobenius transcription records reported millisecond medians. The original solver, matching input files, exact query definitions and timing boundaries are still needed for direct reproduction. [Reproduction prerequisites](benchmarks/tweet_reproduction.template.json)

## Recovering small circuits from DIMACS CNF

Ordinary CNF solving now defaults to `--cnf-circuit=wide`. The recognizer pairs ternary clauses with their two binary implications to recover signed AND gates. It consumes clause multiplicities, resolves forced gate orientations and checks for an acyclic dependency order. Unit clauses specify the required circuit outputs. Up to 17 free variables are eligible. The search uses only the DIMACS file. It reconstructs a complete model and checks every original clause before returning SAT. Ambiguous, cyclic or unsupported encodings, exhausted budgets and searches without a witness continue through the existing solver and proof path. Scoped queries, native XOR and hybrid proof routes retain their existing handling.

Each eligible wide simulation evaluates eight 64-bit words per gate visit. Select `--cnf-circuit=word` for one word per gate or `--cnf-circuit=off` for the prior search. Recovery is bounded to 32,768 variables, 350,000 literal-stream entries and 16 orientation passes.

The frozen 30-case comparison used the previous and current Release binaries and Kissat 4.0.4 on the same original CNF bytes on CPU 4 of the i7-8750H. Every cell below uses three single-core trials and a 30-second cap. Suite scores sum the per-case medians. The final column first adds each independent checker time to its own trial and then takes the per-case medians.

| Entry | Four-round CNF | Suite solver | Suite solver plus checker |
| --- | ---: | ---: | ---: |
| Previous structured profile | 13.053 s | 13.847 s | 16.434 s |
| New structured profile | 13.15 ms | 0.397 s | 2.981 s |
| Kissat | 6.868 s | 8.413 s | 13.605 s |

All 270 answers verified. The new profile won 14 of the 30 time comparisons with Kissat. Its largest improvement came from recovering 4,151 gates and 17 primary inputs in the four-round CNF. The build SHA-256 values were `5c4609634f7abf0c5bbc15309eca75196eaf33133df027074429de7507ac463d` for the previous binary and `040dd6ca66f4eaeea014376a88ca131628089afa7d0376cfd185ccfb3298a537` for the measured candidate.

The separate width comparison used CPU 1 and default CNF settings. On the original target, the one-word path took 16.18 ms and the wide path 12.12 ms. On a renamed, sign-flipped and shuffled copy, the wide path took 11.50 ms. A separately seeded four-round CNF took 12.01 ms wide versus 6.169 s with Kissat. On the small fresh three-round case the one-word path led at 6.52 versus 7.88 ms. All 36 answers verified. On the four locked public competition formulas, each solver verified the same one SAT answer and timed out on the other three at 60 seconds. Each original input ran once per solver on the same assigned core. Both Release and ASan/UBSan passed all 12 test targets. The score includes process creation, reading the CNF and producing the answer. The runtime on other SAT families depends on their structure. [Per-trial measurements](docs/cnf-recovery-trials.csv)

```sh
python3 tools/bench/structure_compare.py --old /path/to/previous/hybrid-sat --cpu 4 --output results/cnf-analogue-repeat --analogue-manifest results/m12/analogue/instances.json
python3 tools/bench/recovered_circuits.py --original results/m12/materialized/analogue/24-sha4-planted/query.cnf --cpu 1 --output results/cnf-width-repeat
```

## License

Hybrid SAT Solver is available under the [MIT License](LICENSE). Third-party benchmarks and dependencies carry their own licenses.
