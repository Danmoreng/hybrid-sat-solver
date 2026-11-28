# Ryzen 5 7600 Benchmark Report

## M33 · Measurement environment

The transferred checkout was at `b6a380c46846353855e6857c7ba9d81a47a134ae`. A separate `perf/ryzen-7600` worktree kept desktop builds and results apart from the Intel reference data.

The AMD Ryzen 5 7600 has six physical cores, twelve logical CPUs, 30 GiB of usable RAM, and microcode `0xa60120c`. Linux `7.2.9-1-MANJARO` exposed CPUs 0–11 and `avx2`, `avx512f`, and `avx512vl` to the container. CPU 11 is CPU 5's SMT sibling. Paired solver and verifier runs used CPU 5. The concurrent GPU jobs were assigned away from both logical CPUs. CPU temperature, sysfs frequency, and sibling utilization were logged separately. Boost was active. The driver reported `amd-pstate-epp`, governor `powersave`, and EPP `balance_performance`. The PBO setting was unavailable.

| Artifact | SHA-256 |
|---|---|
| `build/frobenius-final/hybrid-sat` | `416aad3d9e958380e080e061d6beba9ec38173a08799514a6c519ad357e1f89d` |
| `build/frobenius-reference/hybrid-sat` | `e2cfbc1d4b2e2a81a950196f44bc9dc9c1e771e900285396ed4ec4e234dfc0d6` |
| `build/frobenius-reference/kissat` 4.0.4 | `e658ce25335648bf48f86cea7bedea27652c1182f2409b882204e0de2f96111a` |
| `benchmarks/frobenius/manifest.json` | `af030b6838aa6f99d99f36db11981c8f0c0aad4b3dc59553b68eac4dd4d268cc` |

All three binaries were executable. The Intel final binary matches the published reference hash. Its build record names the then-current Git HEAD `425976c`. The recorded source-file hashes match both the measured revision `52583cd` and the transfer HEAD `b6a380c`.

The linked benchmark checkout contains commit `96b57c7b7e3ed8261f5b647f6253edf97d0c2528`. `python3 tools/bench/frobenius.py prepare` unpacked all 94 inputs. An independent pass checked the 94 SHA-256 values against the manifest. Inputs are under `results/frobenius-m21-m32/inputs/` and the full local environment log is `results/ryzen7600/m33-environment.txt`.

## M34 · Transferred binaries

Both solvers warmed up on the public 2-bit CNF. Then each ran in three alternating pairs at 2, 8, and 11 bits under a 10 s limit and at 12 bits under a 60 s limit. Every run started a fresh process. All 24 measured trials and both warmup trials produced a verified DIMACS model and the expected SHA-256 digest. The table reports medians in seconds and the minimum and maximum solver times. Total time is the median of each trial's combined solver and verification time.

| Bits | Binary | Solver, s (min–max) | Verification, s | Total, s | Intel solver, s |
|---:|---|---:|---:|---:|---:|
| 2 | Hybrid | 0.118 (0.118–0.118) | 0.441 | 0.559 | 0.267 |
| 2 | Kissat | 0.047 (0.043–0.055) | 0.440 | 0.487 | 0.101 |
| 8 | Hybrid | 0.120 (0.120–0.122) | 0.448 | 0.570 | 0.271 |
| 8 | Kissat | 0.790 (0.740–0.826) | 0.455 | 1.248 | 1.596 |
| 11 | Hybrid | 0.124 (0.122–0.126) | 0.452 | 0.576 | 0.275 |
| 11 | Kissat | 1.370 (1.254–1.522) | 0.449 | 1.820 | 2.076 |
| 12 | Hybrid | 0.121 (0.120–0.129) | 0.450 | 0.571 | 0.275 |
| 12 | Kissat | 18.533 (16.721–21.832) | 0.456 | 18.989 | 42.085 |

The historical results come from the [Intel trials](final-trials.csv) and the [12-bit Kissat trial](m26-trials.csv). Input and binary hashes match. At 12 bits, the identical Hybrid binary was about 2.28× faster on Ryzen than on Intel. The factor for Kissat was 2.27×. Hybrid's 12-bit advantage over Kissat was about 153–154× on both machines using solver time. On Ryzen it was about 33× with independent verification included.

CPU 11 was 0.47% busy in the recorded window. Samples reported about 5.145–5.150 GHz on CPU 5 and 62.4–73.9 °C Tctl. Local trial times, diagnostics, raw witnesses, and verifier output are under `results/ryzen7600/copied-*`. The export and telemetry are `m34-copied-trials.csv` and `m34-copied-telemetry.csv`.

```bash
out=results/ryzen7600
old='frozen build/frobenius-final/hybrid-sat --frobenius=adaptive'
ref='kissat kissat'
bench=(taskset -c 5 python3 tools/bench/frobenius.py run)
"${bench[@]}" cnf "$out/copied-smoke" 2 --cpu 5 --timeout 10 --repetitions 1 --variant "$old" --variant "$ref"
"${bench[@]}" cnf "$out/copied-fast" 2 8 11 --cpu 5 --timeout 10 --repetitions 3 --variant "$old" --variant "$ref"
"${bench[@]}" cnf "$out/copied-k12" 12 --cpu 5 --timeout 60 --repetitions 3 --variant "$old" --variant "$ref"
```

## M34 · Local rebuild

The rebuild used the pinned commits in `dependencies.lock.json`, GCC and G++ 16.2.1 from `/usr/bin`, CMake 4.4.4, Ninja 1.13.2, and OpenSSL 3.6.5. The other GCC on the initial `PATH` was version 12.5.0. Builds used two jobs on the reserved CPUs 5 and 11. The system lacked static libraries needed to link CryptoMiniSat. `--cms-dynamic` builds its pinned source with the installed GMP and zlib libraries. LeakSanitizer could not run the CaDiCaL probe in the sandbox, so dependency configuration and the Debug test used `ASAN_OPTIONS=detect_leaks=0`. AddressSanitizer and UndefinedBehaviorSanitizer instrumentation remained active.

| Local artifact | SHA-256 |
|---|---|
| Release and frozen baseline | `7de7eeb821bad82cbb1356014cdedae1bbb9656b2f9c7ce8e99ff2599476bccf` |
| Debug | `13cf647e16752b9d3cd0d41d4f53307464fc11ef56d9d91230accf92ad853d2a` |
| Locally built Kissat 4.0.4 | `beb3683634ff40b43be40ce35979d3f1883d6360d5cfcf1df98632985d26326b` |
| Release `compile_commands.json` | `c9436ac80fbe32f879307594bfe4844799ea5c400d78b8d6cfb47b1bf07865f1` |
| Debug `compile_commands.json` | `a4479bb39e9caf23c5c7f3b91e5861619cff8b56b56f15d9706b3ec3593d285a` |

Release and Debug each passed 12 of 12 CTest targets. The campaign retains the transferred Kissat as its fixed reference. The locally built Kissat is recorded separately. `build/ryzen7600-baseline/` contains the frozen release, build record, and compiler commands. Complete local logs are in `results/ryzen7600/m34-build.log` and `.deps/logs/`.

```bash
export PATH="/usr/bin:$PATH" CC=/usr/bin/gcc CXX=/usr/bin/g++
ASAN_OPTIONS=detect_leaks=0 taskset -c 5,11 python3 tools/build_deps.py --jobs 2 --cms-dynamic
taskset -c 5,11 cmake --preset release
taskset -c 5,11 cmake --build --preset release --parallel 2
taskset -c 5,11 ctest --preset release
taskset -c 5,11 cmake --preset debug -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
taskset -c 5,11 cmake --build --preset debug --parallel 2
ASAN_OPTIONS=detect_leaks=0 taskset -c 5,11 ctest --preset debug
```

### Fresh SHA inputs

The Rust 1.93.1 generator reproduced the historical set byte for byte. The development set has twelve tasks and the separate holdout six tasks starting at 21 free bits. Each task has three representations of the same SHA inputs. The frozen Hybrid encoder generated CNFs with `--aiger --copt=off --expect 0=1 --compile-only`. The generator creates a control by permuting only variable IDs. Each manifest binds the verifier to the DIMACS IDs of free bits. Hashes were frozen before solver experiments and confirmed by a second generation pass. Holdouts were measured after the profile was frozen.

| Manifest | SHA-256 |
|---|---|
| [Development](ryzen-fresh-development.json) | `c099b26e670e8547f000d41da6506889c527b8e550f841d20d2dc085cd972ba4` |
| [Holdout](ryzen-fresh-holdout.json) | `2d32d7538cf0a654eedc892b3bcd4282d06d5e3db3316479ad89108535e4652f` |

```bash
python3 tools/bench/frobenius_fresh.py --rustc /path/to/rustc-1.93.1 --ryzen development
python3 tools/bench/frobenius_fresh.py --rustc /path/to/rustc-1.93.1 --ryzen holdout
```

The short local-release series repeated the comparison with transferred Kissat. All 24 models and digests verified. The mixed suite also verified the original proofs for every UNSAT result counted as solved.

| Measurement | Ryzen baseline | Transferred Kissat |
|---|---:|---:|
| 2-bit CNF, median solver time | 0.111 s | 0.043 s |
| 8-bit CNF, median solver time | 0.112 s | 0.622 s |
| 11-bit CNF, median solver time | 0.114 s | 0.806 s |
| 12-bit CNF, median solver time | 0.113 s | 16.537 s |
| 12-bit CNF, median with verification | 0.567 s | 16.990 s |
| Mixed, verified | 29/30 (19 SAT, 10 UNSAT) | 24/30 (16 SAT, 8 UNSAT) |
| Mixed, PAR-2 at 30 s | 66.959 s | 378.366 s |

The 10 s boundary pilot verified 16 and 20 bits. Solver times were 0.216 s and 0.341 s for AIG and 0.125 s and 0.243 s for CNF. The 21-bit case reached the limit in both formats. AIG logged `stop=free_inputs`, and CNF logged zero batches at 21 inputs. The sole unresolved mixed case for the Ryzen baseline was `sha256_64r_k16_unsat`. All 90 results with input hashes, verification times, and diagnostics are in the local export `results/ryzen7600/m34-baseline-trials.csv`. The invocation is in `run-m34-baseline.sh` in the same directory.

The concurrent GPU jobs ended during the baseline campaign. The local log `results/ryzen7600/host-changes.txt` records the change. Kissat ran faster in the second window, so the two Hybrid binaries were also measured in an alternating same-session comparison on CPU 5. Later builds used six physical cores.

The direct comparison after the GPU jobs ended ran eleven pairs each at 8 and 12 bits. All 44 models verified. The local release won 11 of 11 per case, with median solver speedups of 1.076× and 1.080×. At 12 bits the medians were 0.112 s and 0.120 s, or 0.565 s and 0.574 s including verification. The repeats used `--frobenius=adaptive` for both binaries, CPU 5, and a 10 s limit. The individual measurements are in `results/ryzen7600/m34-same-session.csv`.

Large incomplete proofs from timeouts were archived as `proof.*.zst`. Decompressed bytes were checked against the SHA-256 in the run record. `results/ryzen7600/m34-timeout-proof-archives.txt` lists the archives and hashes. M42 evaluates the full 300 s Ryzen baseline.

## M35 · Free-support cap

`--packed-max-free=N` applies to adaptive Frobenius search on AIG and recovered CNF. The default is 20. M35 tested 24 with the existing 200–900 ms adaptive budget and AVX2 selection. The kernel still materializes individual batches. Both paths log actual free inputs, batches, assignments, kernel time, and stop reason. The start of subsequent CDCL is logged and a completed backend call reports its own timing. For a timeout, the external limit gives the reliable bound.

| Representation and case | Baseline and 20-bit control | Cap 24, median solver time |
|---|---|---|
| Public AIG, 21 bits | 0/3 each at 10 s | 3/3, 0.632 s |
| Public CNF, 21 bits | 0/3 each at 10 s | 3/3, 0.518 s |
| Fresh AIG, 21 bits, early witness | 0/3 each at 10 s | 3/3, 0.334 s |
| Fresh AIG, 22 bits, early witness | 0/3 each at 10 s | 3/3, 0.400 s |
| Public AIG and CNF, 22 and 24 bits | 0/3 each at 10 s | 0/3 each, kernel stopped at 900 ms |

For the public 22-bit case, the kernel processed about 2.9 million AIG assignments and 3.1 million CNF assignments before the limit. Projected full-space times were about 1.36 s and 1.44 s. At 24 bits they were 5.50 s and 5.88 s. All variants and repeats verified the 8-, 12-, 16-, and 20-bit public controls. Their medians stayed close to baseline, for example 0.246 s versus 0.246 s at 20-bit CNF. The initial fresh AIG-expanded CNFs have about 188,000 variables, above the 150,000-variable limit in `recover_definitions`. They scored 0/3 each and did not enter packed search. The new direct DIMACS export preserves the compact upstream gate clauses for later experiments.

`results/ryzen7600/m35-trials.csv` contains all 171 trials, diagnostics, and checks. The raw runs and exact invocations are in `m35-aig/`, `m35-cnf/`, `m35-fresh/`, and `run-m35.sh` in that directory. The measured binary has SHA-256 `261643ab4e9b525fe193c701fea9f9fbb5297ac083757d27ddccc52b62ddf1c2`. The patch against `b6a380c` is `m35-source.patch` with SHA-256 `60eb4469d2a4e2688c0f0e57ed7e5e8a57e2e5b8bcfa3063245cae0c3ab8c35e`. Release and ASan/UBSan circuit tests passed, including zero support, partial batches, assumptions, and invalid ranges.

M36 keeps 24 as the experimental support cap. The elapsed-time budget was the measured bottleneck at 22 and 24 bits.

### Compact CNF controls

Before tuning M36, the upstream generator also exported direct DIMACS for the same development and holdout tasks. This keeps the compact XOR, majority, and selection clauses. Before export, the Rust generator checks that free inputs are live and appear first in the variable order. The early 21-bit case has 44,375 variables and 286,452 clauses in direct DIMACS. Both manifests are frozen and reproducible.

| Manifest | SHA-256 |
|---|---|
| [Direct DIMACS development](ryzen-fresh-direct-development.json) | `dc7d26aff15afd48597ea8dbc37cc4f40b8346523dcd84da60a6a61499cec096` |
| [Direct DIMACS holdout](ryzen-fresh-direct-holdout.json) | `f4c049abd446c85f10a14579d3a110357e2044c0b39ecce4c3fd86677ac580c0` |

`python3 tools/bench/frobenius_fresh.py --rustc /path/to/rustc-1.93.1 --ryzen development --cnf-layout direct` reproduces the direct development inputs. Use `--ryzen holdout` for the independent holdout partition.

## M36 · Throughput and search budget

The ablation holds free support at 24 and uses AVX2 with the existing grouping selection. `--packed-budget-ms=N` sets a ceiling. The kernel estimates cost from the first 32 word batches, which count toward the search. The external limit was 18 s for every variant. The 27 boundary trials per variant cover public AIGs and CNFs at 21, 22, and 24 bits plus three new cases with witnesses at different positions.

| Variant | Boundary verified | Boundary PAR-2, s | Controls verified | Control PAR-2, s |
|---|---:|---:|---:|---:|
| Frozen baseline | 0/27 | 972.000 | 21/21 | 4.167 |
| 900 ms | 12/27 | 547.880 | 21/21 | 4.104 |
| 2,000 ms | 24/27 | 131.151 | 21/21 | 4.109 |
| 5,000 ms | 27/27 | 38.080 | 21/21 | 4.103 |
| 15,000 ms | 27/27 | 38.047 | 21/21 | 4.111 |

At 5 s, median public AIG solver times were 0.623 s, 1.342 s, and 1.354 s for 21, 22, and 24 bits. CNF medians were 0.526 s, 1.175 s, and 1.189 s. The fresh late 24-bit AIG was unresolved in all three 2 s pairs and verified in all three 5 s pairs. The median with setup was 5.012 s. In one run the initial full-space projection was 5.04 s. The projection based on work through the witness was 4.79 s. Across the nine boundary cases in repetition 0, initial batches projected about 4–24% above the full-search extrapolation for the kernel.

The partial-structure control adds 19,432 clauses on disjoint new variables to the public 8-bit CNF. With 277,592 of 297,024 clauses covered (93.46%), the packed path logged `stop=coverage` and zero assignments. The complete solver returned a verified model. The unstructured controls produced verified UNSAT proofs. Retrieval of proofs and model checking are recorded separately in the raw results.

Later experiments use the 5 s ceiling. It cuts boundary PAR-2 by about 93% against 900 ms with the same cap. The 15 s variant had identical coverage and nearly identical PAR-2. All 240 trials are in `results/ryzen7600/m36-trials.csv`. `run-m36.sh` defines variants and `m36-make-partial.py` generates the partial-structure control. Binary SHA-256 is `aab67822601d322b74d1bef7f9435b9d3b5e619c619b4d207b7932412acb0b3a`. The source patch against `b6a380c` has SHA-256 `ecb940c49ad740ff00e7cf27c74effedd8990221c0976cbe58eac4a06d7926b4`. Circuit and policy tests passed in Release and ASan/UBSan.

## M37 · Direct AVX-512 kernel

`--packed-kernel=avx512` and `avx512-grouped` process the same 512 assignments per batch as AVX2. Input, gate, and assignment order match within each grouping mode. ZMM functions carry local ISA targets. Dispatch checks AVX512F and XCR0 for XMM, YMM, mask, and ZMM state. Diagnostics report requested and actual kernels. Forced selection also works on the large-CNF recovery path. `--packed-disable-avx512` reproduces fallback to the matching portable kernel.

The circuit test checks all 1,024 assignments in an AND, XOR, and selection network with inverted signals against an independent evaluator. It also checks unaligned intervals, partial groups, a constant network, invalid ranges, witness reconstruction, and portable fallback on AIG and CNF. Circuit and policy tests passed in Release and ASan/UBSan. `objdump` shows YMM instructions in the AVX2 function and ZMM instructions in AVX512F. The direct AVX512F variant contains zero `vpternlog` instructions. Extracts are in `results/ryzen7600/m37-disassembly.txt`.

| Public AIG | Portable grouped | AVX2 grouped | AVX512F grouped |
|---|---:|---:|---:|
| 21 bits | 2.12 million/s | 3.60 million/s | 3.71 million/s |
| 22 bits | 2.11 million/s | 3.17 million/s | 3.24 million/s |
| 24 bits | 2.12 million/s | 3.10 million/s | 2.87 million/s |

Each of the 27 interval trials evaluated 524,288 assignments on CPU 5. All nine comparisons per AIG had the same witness count and mask checksum. AVX2 throughput projects full-space kernel times of about 0.58 s, 1.32 s, and 5.42 s, close to M36's 0.61 s, 1.35 s, and 5.61 s. M38 shows the broader performance comparison. Interval CSV and commands are under `results/ryzen7600/m37-intervals/`. The release has SHA-256 `95919e85b13c0e6ad1d9b2b59f55b76a8eff16830960bf3011119cf423c01b2c` and the source patch has SHA-256 `905608a5db402a9a620c9007a8a17fea97b55ba5f671130eaa3edb283f30f3e4`.

## M38 · Grouping and ternary logic

The grouped ternary variants replace the three Boolean selection operations in a MUX with `VPTERNLOGQ` using immediate `0xca`. The independent interval test checks every assignment of the mixed AND, XOR, and MUX network. Disassembly confirms ZMM `VPTERNLOGQ` in the 512-bit variant and YMM `VPTERNLOGQ` in the AVX512VL control. The direct 512-bit variant retains separate Boolean operations. Release and ASan/UBSan circuit and policy tests passed.

The first series rotates eight kernels across nine public or fresh AIGs. Portable, AVX2, and AVX512F comparisons use matched grouping. All 216 trials agreed on witness count and mask checksum for each interval. Against grouped AVX2, the median of the nine case-level speedup factors was 1.015× for direct 512-bit, 1.016× for ternary 512-bit, and 0.667× for 256-bit EVEX. The raw results include setup and evaluation time, throughput, nanoseconds per assignment, CLI wall time, and RSS. The measurement system lacked `perf`.

Short and close intervals were repeated eleven times in rotating order on four cases. Values are medians in millions of assignments per second.

| AIG | Grouped AVX2 | Grouped AVX512F | Grouped AVX512F ternary |
|---|---:|---:|---:|
| Public, 16 bits | 3.229 | 3.181 | 3.218 |
| Public, 24 bits | 3.173 | 2.821 | 2.795 |
| Fresh, 22 bits, early witness | 3.460 | 3.614 | 3.589 |
| Fresh, 24 bits, late witness | 3.112 | 2.803 | 2.780 |

The direct 512-bit variant had higher throughput than the ternary variant on the late 24-bit case and was selected for the verified CLI comparison. `results/ryzen7600/m38-intervals/trials.csv` and `m38-tight-intervals/trials.csv` contain all 348 interval trials. The release has SHA-256 `c5aedbe4cec5619350e727ffd9a23ddc7a9b3a9240046bf6f59bec18c04a1c4d`. The source patch has SHA-256 `db6387be4e8a41b7b5992f3491f8fd4002496940ae242778226d1c93a66a76b3`.

The CLI series held support at 24 bits and the search ceiling at 5 s. At 21 bits, verified AIG solver times were 0.627 s for AVX2 and 0.609 s for AVX512F. At 24 bits they were 1.377 s and 1.517 s, or 1.746 s and 1.868 s with verification. Both SIMD kernels solved the three fresh AIGs. Their respective median solver-time factors were 1.033×, 1.027×, and 1.016× in favor of AVX512F. On the direct late 24-bit CNF, grouped AVX2 verified two of three runs. The direct AVX512F variant spent its full 5 s kernel budget on all three runs. On the 12-bit CNF, the automatic ungrouped AVX2 selection took 0.111 s against 0.116 s for grouped AVX2.

AVX-512 missed the automatic selection criteria. AVX2 remains the primary kernel, with AVX-512 and AVX512VL available by explicit selection. The 132 verified or timed-out CLI trials are in `results/ryzen7600/m38-trials.csv`. Command lines are in `run-m38-intervals.sh` and `run-m38-solver.sh`.

## M39 · Small-CNF setup

Profiling the unchanged index path used 2, 8, 12, and 16 free bits. All twelve answers verified. The table gives medians in milliseconds. The solver checks its reconstructed model against every original clause. The export separately records the independent checker.

| Phase | 8 bits | 12 bits |
|---|---:|---:|
| Read DIMACS | 15.55 | 15.53 |
| Collect clauses | 1.69 | 1.66 |
| Normalize and sort ternary clauses | 26.04 | 26.47 |
| Orient AND | 3.73 | 3.76 |
| Recognize majority | 13.26 | 13.32 |
| Recognize MUX | 17.88 | 17.98 |
| Build parity index | 10.21 | 10.27 |
| Orient parity | 0.08 | 0.09 |
| Check clause coverage | 11.39 | 11.48 |
| Topologically order gates | 1.90 | 1.88 |
| Reconstruct model | 0.12 | 0.12 |
| Check model against original clauses | 0.57 | 0.58 |

Sorting was the most expensive individual phase. `--cnf-recovery-index=keyed` computes the key once per ternary clause and retains original literal order for orientation. `shared` reuses the same index for majority and MUX. `keyed-shared` enables both changes and `separate` is the same-build control. All four use ungrouped AVX2. Raw profiles are in `results/ryzen7600/m39-profile.csv`. Profile build SHA-256 is `f98b32208e70fae810cc7f48a49721919fa72daa11148462636a4b4f8afa1d7f`.

The combined variant cut sorting from 26.0–26.3 ms to 5.2 ms. Each solver time is from a fresh process. The public 8- and 12-bit cases used eleven alternating repeats per variant.

| Control | Baseline, s | Separate index in same build, s | Combined, s | Reduction vs. baseline |
|---|---:|---:|---:|---:|
| Public, 8 bits | 0.10969 | 0.10884 | 0.08322 | 24.14% |
| Public, 12 bits | 0.11148 | 0.11016 | 0.08374 | 24.88% |
| Fresh, 8 bits, early witness | 0.11089 | 0.11023 | 0.08345 | 24.75% |
| Fresh, 8 bits, late witness | 0.11181 | 0.11061 | 0.08447 | 24.45% |
| Fresh, 12 bits, early witness | 0.11165 | 0.11050 | 0.08340 | 25.30% |
| Fresh, 12 bits, late witness | 0.11411 | 0.11258 | 0.08560 | 24.99% |

The required combination of public and fresh controls narrowly missed the 25% threshold. The index variants remain opt-in. With independent verification, the public 12-bit median fell from 0.568 s to 0.536 s.

Automatic selection skipped recovery on the reordered public CNF. After four recorded timeouts, that part of the experiment was stopped and recovery was enabled explicitly for the controls that intended to test it. With `--cnf-circuit=large`, all 36 trials on the four reordered or permuted cases verified. The combined variant was about 26–29% faster than the frozen baseline. The unstructured controls produced 30 verified UNSAT results. The circuit test also checks that a contradictory residual clause rejects the model and produces a valid UNSAT proof.

The individual trials and checker data are in `results/ryzen7600/m39-trials.csv`. The ablation build has SHA-256 `e807dcd972435a821819494bbe79cf686cfe8f0c9c554b19d755f0b4b733d28c`. The source patch has SHA-256 `d89720a977168751ba2a2fbf17f6989058ff04df42f821a2ae07fd29f755d3e1`.

The direct Kissat comparison on CPU 5 ran three alternating pairs per case at 60 s. All twelve models and SHA digests verified. The remaining gap divides the published Kissat/Frobenius factor by the locally measured factor.

| Case | Hybrid with combined index, s | Kissat 4.0.4, s | Local speedup | Gap to tweet | Gap to later table |
|---|---:|---:|---:|---:|---:|
| 8 bits | 0.08315 | 0.59884 | 7.20× | 1.03× | 2.16× |
| 12 bits | 0.08376 | 16.14283 | 192.73× | 1.04× | 2.63× |

The [reference table](baseline-sha.csv) records the published times. The paired Ryzen export is `results/ryzen7600/m39-kissat-pairs.csv`.

## M40 · Higher widths

The explicit support cap allows 32 bits on x86-64, with only the current batch resident. The circuit test checks the last five assignments in the 32-bit space and their witness mask. Normal runs independently check hits and reconstructed models. Release and ASan/UBSan circuit and policy tests passed.

`--packed-fold-parity` combines the input inversions of an XOR. Grouping and scratch allocation use the same evaluation plan. The 54 fixed intervals use public AIGs at 21, 22, 24, 26, 28, 30, and 32 bits plus two fresh AIGs with late witnesses. Mask checksums match for every case. The median throughput factor of folding against unchanged AVX2 was 0.915×. On the fresh 24-bit AIG, medians were 3.078 million/s and 2.889 million/s. In normal CLI trials with a 7 s ceiling, unchanged AVX2 verified three of three late direct 24-bit CNFs in a median 4.482 s. The folded variant verified three of three in a median 4.855 s. Folding remains opt-in.

| Public CNF | Cap 24 | Cap 32, unchanged kernel | Cap 32, XOR folding |
|---|---|---|---|
| 25 bits | Timeout at 18 s | Verified in 1.207 s | Verified in 1.264 s |
| 26 bits | Timeout at 18 s | Verified in 10.994 s | Verified in 11.269 s |
| 28, 30, and 32 bits | Timeout at 18 s each | Timeout at 18 s each | Timeout at 18 s each |

The high-width pilots used at most 15 s of kernel time. At 32 bits, the unchanged kernel evaluated about 50.95 million assignments before its internal limit. That throughput projects roughly 21 minutes for the full 32-bit search space. The public 25- and 26-bit witnesses passed original-clause and digest checks.

The primary data are `results/ryzen7600/m40-intervals/trials.csv` and `m40-trials.csv`. Invocations are in `run-m40-intervals.sh` and `run-m40-end-to-end.sh`. Release SHA-256 is `71fd5774dfe6b26c950c21a5c96ac0f99cc764575bf77d524b9dc53698821251`. Source patch SHA-256 is `dffa3be52ba338470024a91df3e3344cf1c09f3dcaa496ce9b69c6308db7ac6f`.

At 26 bits, three alternating confirmation runs per variant used the 18 s protocol. Cap 26 with unchanged grouped AVX2 verified 3/3, with times of 11.184–11.240 s and median 11.202 s. The frozen baseline and cap 24 in the same build each reached the external limit three times. See `results/ryzen7600/m40-confirm.csv`.

## M41 · Ryzen profile

`--frobenius=ryzen` uses adaptive circuit recovery with coverage checking. At 30,000 or more circuit nodes it allows up to 26 free inputs. The ceiling is 5 s for 21–23, 7 s for 24, and 15 s for 25–26 free inputs. The throughput estimate from the first batches can reduce the budget further. Up to 20 free inputs keep the existing 900 ms maximum. The size gate keeps the mixed 16-round SHA CNF with 32 inputs and about 7,400 recognized gates on its existing path.

Automatic selection uses ungrouped AVX2 for short searches and grouped AVX2 for larger circuits with at least 15 free inputs and 60,000 nodes. Runtime detection falls back to the corresponding portable kernel on CPUs without AVX2. AVX-512, XOR folding, and CNF index variants remain opt-in. The complete solver takes over after an interrupted or exhausted packed search.

The [reproduction guide](ryzen7600-reproduce.md) gives setup commands, a short verified comparison, and the full final invocations. The [experiment archive](ryzen7600-experiments/README.md) records the development invocations and cumulative source patches.

The mixed suite uses a 30 s limit and independent model and proof checks. The same-build control opts out using the previous adaptive profile. Release and ASan/UBSan each passed all twelve CTest targets before this series.

| Profile | Verified | SAT | UNSAT | PAR-2, s |
|---|---:|---:|---:|---:|
| Frozen Ryzen baseline | 29/30 | 19 | 10 | 66.943 |
| Adaptive control in the same build | 29/30 | 19 | 10 | 66.941 |
| Ryzen profile | 29/30 | 19 | 10 | 66.939 |

The Ryzen profile confirmed all 29 baseline cases, including the XOR and multiplier proofs. The mixed case `sha256_64r_k16_unsat` reached the limit in all three variants. `results/ryzen7600/m41-mixed.csv` contains all 90 results. Byte-verified archives of large incomplete proofs are listed in `m41-timeout-proof-archives.txt`.

The short public CNF series used 18 s per trial and stopped each profile after three consecutive timeouts. The Ryzen profile verified 26/32 against the baseline's 20/32. Summed PAR-2 was 234.962 s and 434.500 s, respectively. At the largest verified width, 26 bits, solver and independent check took 11.153 s and 0.461 s. The export `results/ryzen7600/m41-public.csv` includes skipped rows.

Both profiles verified all 15 historical regression inputs, including earlier fresh SHA cases, M26 reorderings with explicit recovery, M27 word cases, and the M31 multiplier counterexample. See `results/ryzen7600/m41-legacy-controls.csv`.

The tested release has SHA-256 `48667a9dbb54495e2d945afb679b02007976f6c249d2363dabbe548bb651722c`. The Debug build has SHA-256 `2d9af171c8466e2ee50d6e26ff42f5f04e0fc98e392433b5c7c7692e1072f171`. Local archives in `results/ryzen7600/archives/` retain the Rust toolchain and expanded M35 inputs. Both archives were checked byte for byte against their original directories. For M35 replay, extract them from the worktree root with `zstd -dc ARCHIVE | tar -xf -`.

The solver revision and profile were frozen at `c5ce9577b7b61469c68f4cffe47fbf83076cadc4` before the new holdouts were opened. The build record identifies that revision and confirms the same measured release SHA-256. Each of the six held-out tasks was measured as AIG, direct CNF, and variable-permuted CNF at 10 s.

| Holdout format | Ryzen baseline | Ryzen profile |
|---|---:|---:|
| AIG | 0/6 | 6/6 |
| CNF | 0/6 | 6/6 |
| Permuted CNF | 0/6 | 5/6 |
| Total verified | 0/18 | 17/18 |
| PAR-2, s | 360.000 | 39.330 |

The early permuted 21-bit CNF was the only unresolved Ryzen-profile case. Every solved representation passed both original-model and SHA digest checks. The [individual holdout trials](ryzen7600-holdout-trials.csv) include times, limits, and input hashes. Holdout results use the frozen profile.

## CryptoMiniSat pilot

Pinned CryptoMiniSat revision `97c6efeae45d93c45d2ebc3e4e83c2014c79513d` is version 5.18.0. The locally built binary has SHA-256 `1c9d0390881f4aea4e227c984e50d2c2e2e382c2595cc45f40a54871fd6dcf5d`. Each case ran in one pair on identical DIMACS bytes and CPU 5, using `--threads 1 --verb 0 --seed 0` with a 10 s external limit. The pilot measures these three CNFs under the default solving options.

| Free bits | Ryzen profile, solver / verified total | CryptoMiniSat, solver / verified total |
|---|---:|---:|
| 2 | 0.108 s / 0.588 s | 3.318 s / 3.759 s |
| 8 | 0.110 s / 0.568 s | Timeout at 10 s |
| 12 | 0.110 s / 0.561 s | Timeout at 10 s |

All four answers passed original-clause and SHA digest checks. The [six individual pilot trials](ryzen7600-cryptominisat-trials.csv) record timing and input hashes. `compare-cryptominisat.py` records the exact commands and verifiers.

## M42 · Final measurements

The final run uses the frozen release from `c5ce957` and the same Ryzen baseline. The mixed series completed at 30 s per trial. Independent checkers verified the corresponding SAT models and UNSAT proofs.

| Profile | Verified | PAR-2, s |
|---|---:|---:|
| Ryzen profile | 29/30 | 66.958 |
| Transferred Kissat 4.0.4 | 24/30 | 378.392 |

The Ryzen profile won 15 of 24 jointly verified pairs, with a median paired solver speedup of 2.626×. `results/ryzen7600/m42-mixed.csv` and `m42-mixed-summary.md` contain individual times, verification costs, and totals. The hash-checked archives of incomplete proofs are listed in `m42-timeout-proof-archives.txt`. The complete invocation log and telemetry are `m42.log` and `m42-telemetry-*.csv` locally.

### Complete 300 s SHA series

The run resumed on November 28, 2026, with the recorded binaries and the remaining cases. Each profile stopped after three consecutive timeouts. All returned witnesses passed the original input and SHA-256 digest checks. Each timeout or rule-skipped SHA case contributes 600 s to PAR-2.

| Suite | Profile | Verified | Timeouts | Skipped | PAR-2, s |
|---|---|---:|---:|---:|---:|
| SHA CNF | Frozen Ryzen baseline | 21/32 | 5 | 6 | 6,883.751 |
| SHA CNF | Ryzen profile | 26/32 | 3 | 3 | 3,619.531 |
| SHA CNF | Kissat 4.0.4 | 16/32 | 3 | 13 | 9,944.236 |
| SHA AIG | Frozen Ryzen baseline | 20/32 | 3 | 9 | 7,204.120 |
| SHA AIG | Ryzen profile | 26/32 | 3 | 3 | 3,622.049 |

- **SHA CNF vs. Frozen Ryzen baseline**. The Ryzen profile won 19/21 jointly verified pairs. Median paired solver speedup was 1.009×.
- **SHA CNF vs. Kissat 4.0.4**. The Ryzen profile won 14/16 jointly verified pairs. Median paired solver speedup was 6.285×.
- **SHA AIG vs. Frozen Ryzen baseline**. The Ryzen profile won 14/20 jointly verified pairs. Median paired solver speedup was 1.002×.

The [220 individual trials](ryzen7600-final-trials.csv) contain input and binary hashes, solver time, verification time, and their sum. The [reproduction guide](ryzen7600-reproduce.md) records the commands.

### Public SHA CNF comparisons

Times are solver seconds. The local speedup divides local Kissat time by Ryzen-profile time. The remaining gap divides the published Kissat/Frobenius advantage on the Ryzen 9 5950X by that local speedup, using matching measured values. Inequalities indicate local timeout bounds. [Tweet table](https://github.com/lukehutch/SAT-benchmarks/blob/3206f869d2c591ee3630535b2dc797ea13150475/sha256-64r-nonce-scaling/README.md) · [Later table](https://github.com/lukehutch/SAT-benchmarks/blob/96b57c7b7e3ed8261f5b647f6253edf97d0c2528/sha256-64r-nonce-scaling/README.md)

| Free bits | Ryzen baseline, s | Ryzen profile, s | Local Kissat, s | Local speedup | Gap to tweet | Gap to later table |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.002908 | 0.002628 | 0.001816 | 0.691× | 1.34× | 1.29× |
| 2 | 0.108854 | 0.107452 | 0.041062 | 0.382× | 1.81× | 3.59× |
| 3 | 0.108184 | 0.108232 | 0.209092 | 1.93× | 1.52× | 3.4× |
| 4 | 0.108861 | 0.107745 | 0.234258 | 2.17× | 1.68× | 4.23× |
| 5 | 0.110665 | 0.109466 | 0.245283 | 2.24× | 1.66× | 3.1× |
| 6 | 0.109312 | 0.108379 | 0.416849 | 3.85× | 1.41× | 3.47× |
| 7 | 0.109244 | 0.108930 | 0.451016 | 4.14× | 1.5× | 3.56× |
| 8 | 0.110186 | 0.109467 | 0.599326 | 5.47× | 1.36× | 2.85× |
| 9 | 0.111727 | 0.110508 | 1.208700 | 10.9× | 1.4× | 2.95× |
| 10 | 0.109957 | 0.108953 | 5.446911 | 50× | 1.32× | 2.91× |
| 11 | 0.111184 | 0.109783 | 0.778932 | 7.1× | 1.38× | 3.73× |
| 12 | 0.111953 | 0.110671 | 16.185270 | 146× | 1.37× | 3.46× |
| 13 | 0.112657 | 0.112116 | 15.704190 | 140× | 1.39× | 2.99× |
| 14 | 0.116554 | 0.115828 | 36.110891 | 312× | 1.3× | 3.19× |
| 15 | 0.123614 | 0.122318 | 24.353909 | 199× | 1.39× | 3.17× |
| 16 | 0.123831 | 0.124679 | 242.248411 | 1.94e+03× | — | — |
| 17 | 0.140813 | 0.139553 | >300 | >2.15e+03× | — | — |
| 18 | 0.178278 | 0.176123 | >300 | >1.7e+03× | — | — |
| 19 | 0.242980 | 0.240878 | >300 | >1.25e+03× | — | — |
| 20 | 0.244691 | 0.242692 | skipped | — | — | — |
| 21 | >300 | 0.521771 | skipped | — | — | — |
| 22 | >300 | 1.185718 | skipped | — | — | — |
| 23 | 281.254866 | 1.191986 | skipped | — | — | — |
| 24 | >300 | 1.174164 | skipped | — | — | — |
| 25 | >300 | 1.199369 | skipped | — | — | — |
| 26 | >300 | 11.781723 | skipped | — | — | — |
| 27 | skipped | >300 | skipped | — | — | — |
| 28 | skipped | >300 | skipped | — | — | — |
| 29 | skipped | >300 | skipped | — | — | — |
| 30 | skipped | skipped | skipped | — | — | — |
| 31 | skipped | skipped | skipped | — | — | — |
| 32 | skipped | skipped | skipped | — | — | — |

### Public SHA AIG comparisons

Local results use the Ryzen 5 7600. Published values are direct AIG times on the Ryzen 9 5950X. These are cross-hardware comparisons. [Published reference values](baseline-sha.csv)

| Free bits | Ryzen baseline, s | Ryzen profile, s | Frobenius tweet, s | Frobenius later table, s |
|---:|---:|---:|---:|---:|
| 1 | 0.002725 | 0.002391 | 0.001320 | 0.002190 |
| 2 | 0.147104 | 0.146994 | 0.033380 | 0.014000 |
| 3 | 0.200425 | 0.191447 | 0.033150 | 0.013890 |
| 4 | 0.197780 | 0.197206 | 0.033310 | 0.014580 |
| 5 | 0.192661 | 0.193604 | 0.034020 | 0.015250 |
| 6 | 0.196661 | 0.196492 | 0.033720 | 0.017400 |
| 7 | 0.193750 | 0.202720 | 0.034650 | 0.020370 |
| 8 | 0.195006 | 0.194873 | 0.034020 | 0.018040 |
| 9 | 0.194562 | 0.195018 | 0.042000 | 0.016050 |
| 10 | 0.197952 | 0.197130 | 0.041970 | 0.020160 |
| 11 | 0.197039 | 0.196967 | 0.041340 | 0.016970 |
| 12 | 0.198890 | 0.198368 | 0.041890 | 0.019840 |
| 13 | 0.198263 | 0.197705 | 0.042580 | 0.022570 |
| 14 | 0.204148 | 0.203148 | 0.059080 | 0.027060 |
| 15 | 0.208117 | 0.209645 | 0.059640 | 0.027430 |
| 16 | 0.210927 | 0.211344 | 0.062980 | 0.027100 |
| 17 | 0.227713 | 0.223281 | 0.065770 | 0.032770 |
| 18 | 0.272988 | 0.275332 | 0.072800 | 0.040860 |
| 19 | 0.343001 | 0.338897 | 0.087790 | 0.053260 |
| 20 | 0.340783 | 0.339128 | 0.118280 | 0.089470 |
| 21 | >300 | 0.629738 | 0.175610 | 0.128850 |
| 22 | >300 | 1.357981 | 0.290590 | 0.184310 |
| 23 | >300 | 1.330725 | 0.528350 | 0.366050 |
| 24 | skipped | 1.412786 | 0.984260 | 0.560890 |
| 25 | skipped | 1.360592 | 2.510000 | 0.945160 |
| 26 | skipped | 11.845079 | 4.360000 | 2.310000 |
| 27 | skipped | >300 | 8.080000 | 4.020000 |
| 28 | skipped | >300 | 15.460000 | 8.230000 |
| 29 | skipped | >300 | 30.180000 | 17.520000 |
| 30 | skipped | skipped | 59.670000 | 30.760000 |
| 31 | skipped | skipped | 124.630000 | 46.230000 |
| 32 | skipped | skipped | 249.850000 | 87.160000 |

### Final validation

After both SHA series completed, Release and Debug each passed 12/12 CTest targets on the frozen binaries. Debug used the default sanitizer settings, with no environment override for leak detection. A checksum pass confirmed both candidate binaries, the Ryzen baseline, transferred Kissat, and the two frozen manifests after testing.

On public SHA inputs, the Ryzen profile verified five more CNFs and six more AIGs than the Ryzen baseline. The same-build SIMD comparisons in M37–M38 support retaining AVX2 as the default. The identical-binary comparison in M34 measured a 2.28× Ryzen improvement over the Intel host at 12 bits. These results characterize this benchmark suite and measurement protocol.

## CryptoMiniSat follow-up and overview figure

The full follow-up used the pinned CryptoMiniSat 5.18.0 revision and binary hash listed in the pilot. Its CNF and mixed inputs match the M42 input hashes. Each instance ran in a new process on CPU 5 of the Ryzen 5 7600. The follow-up used the same core, limits, and verification protocols as M42 in a separate measurement session.

For SHA CNF, CryptoMiniSat used `--threads 1 --verb 0 --seed 0`. The runner checked models against the original DIMACS and independently recomputed the digest. CryptoMiniSat verified all cases through 13 bits. The 13-bit case took 298.160 s. The 14-, 15-, and 16-bit cases reached the 300 s limit and the remaining cases were skipped by the three-timeout rule.

For the mixed suite, the solver used one thread, its default seed 0, quiet output, and binary XLRUP proof output (`--xlrup 2`). The verifier accepted ten UNSAT proofs and checked seventeen SAT models. `sha256_64r_k16_sat` and `sha256_64r_k20_sat` reached the shared 1 GiB proof-size limit after 24.063 and 28.043 s, respectively. `sha256_64r_k16_unsat` reached the 30 s solver limit. The runner resumed from saved trials after recording the first proof-size limit. Both segments used the same solver, checker, and resource limits.

| CryptoMiniSat suite | Verified | Timeouts | Proof-size limits | Skipped | PAR-2, s |
|---|---:|---:|---:|---:|---:|
| Public SHA CNF, 300 s | 13/32 | 3 | 0 | 16 | 12,324.950 |
| Mixed CNF, 30 s | 27/30 | 1 | 2 | 0 | 195.047 |

Every unverified mixed result contributes 60 s to PAR-2. The mixed-suite scores for the Ryzen profile and Kissat come from M42. The Frobenius, Kissat, and CryptoMiniSat reference values at the top right come from Luke Hutchison's CNF results on the Ryzen 9 5950X. The AIG panel uses the published direct AIG results and the two local AIG profiles.

[README figure (SVG)](ryzen7600-benchmarks.svg) · [CryptoMiniSat trials](ryzen7600-cryptominisat-full.csv) · [Published reference values](published-5950x-sha.csv) · [Upstream benchmark table](https://github.com/lukehutch/SAT-benchmarks/blob/96b57c7b7e3ed8261f5b647f6253edf97d0c2528/sha256-64r-nonce-scaling/README.md)
