# Ryzen 5 7600 Benchmark Plan

**Objective.** Reproduce the final Intel baseline on the desktop. Investigate the step from 20 to 21 free SHA bits, reduce CNF recovery overhead, and compare AVX-512 against the fastest AVX2 kernel. Preserve enough information for another reader to reconstruct the inputs, rerun the commands, and verify the answers.

Run M33–M42 in sequence from the transferred checkout. Measure locally, implement the experiments, check models and proofs, and record the outcome of each change, including rejected variants. Retain the Intel data and earlier measurement directories as references. Store desktop results separately and close with a verified, versioned desktop report.

## References and objectives

The measured Intel revision is `52583cd`. Commit `1ed5858` records the completed campaign. The frozen solver is `build/frobenius-final/hybrid-sat`, SHA-256 `416aad3d9e958380e080e061d6beba9ec38173a08799514a6c519ad357e1f89d`, with `--frobenius=adaptive`. The older solver under `build/frobenius-reference/hybrid-sat` is also used to convert AIGs for Kissat. [Intel results](benchmarks/frobenius/final.md) · [Commands and profiles](benchmarks/frobenius/README.md)

| Measurement on the Intel i7-8750H | Desktop starting point |
|---|---|
| Public SHA, 300 s | Hybrid verified 20/32 on both CNF and AIG. Kissat verified 15/32 on CNF. Hybrid reached the limit at 21–23 bits. |
| 12-bit CNF | Hybrid 0.275 s, Kissat 42.085 s. Local speedup 153×. The Kissat-normalized gap was 1.31× to the tweet and 3.31× to the later table. |
| 20-bit CNF | 0.673 s. Adaptive search has a fixed cap of 20 free inputs. |
| 30 mixed CNFs, 30 s | Hybrid 29/30, Kissat 24/30. Summed PAR-2 was 75.23 s versus 400.71 s. |

The short CNF series primarily measures circuit recovery. At 12 bits, recovery alone cost about 225 ms in the M26 pilot. At higher widths, assignment throughput matters. The Ryzen 7600 supports AVX2 and AVX-512. Zen 4 uses internal 256-bit datapaths. A 512-bit instruction can reduce work and instruction count, with the time benefit depending on memory access, clocks, and gate type. On Intel, M24 obtained about 1.4× higher kernel throughput with AVX2 than with the grouped portable kernel, with nearly identical 12–14-bit solver times. Measure both assignments per second and verified time per instance. [Ryzen 5 7600](https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-5-7600.html) · [AMD Zen 4 architecture](https://www.amd.com/content/dam/amd/en/documents/products/epyc/4th-gen-epyc-processor-architecture-white-paper.pdf) · [M24](benchmarks/frobenius/m24.md) · [M26](benchmarks/frobenius/m26.md)

## M33 · Verify the transfer and set up the Ryzen benchmark

1. Start at the root of the transferred checkout. Use Bash on Linux x86-64 because the runner relies on CPU affinity and Linux process limits. On virtualized Linux, record the guest environment and exposed ISA features. Locate the Intel final build, Kissat, manifests, and older logs before rebuilding. A plain Git checkout can omit ignored files. A full directory transfer includes `.git` and `.deps`. Check executable permissions and symlinks.
2. Choose a lightly loaded physical core from the allowed affinity mask. Use `lscpu -e` and `thread_siblings_list` to identify both logical CPUs. Run scored trials sequentially on one logical CPU and leave its SMT sibling free of other benchmark jobs. Avoid builds during measurement. Record processor model, microcode, kernel, compiler, RAM, power profile, boost or PBO settings when visible, and available temperature and frequency readings. Run a short warmup and start a new process for each trial. CPU 4 was the Intel setting.
3. Record Git and binary hashes. Check `avx2`, `avx512f`, and, for later 256-bit EVEX tests, `avx512vl` with `lscpu`. Solver diagnostics must confirm the kernel the OS actually enables. If AVX-512 is unavailable, check the VM or CPU mask and continue the AVX2 work.
4. Use the copied project as the starting point below. A separate Git worktree keeps build caches apart. Reuse a suitable existing worktree when resuming and retain any unrelated local edits.

~~~bash
copy_root="$(pwd -P)"
git status --short --branch
git rev-parse HEAD
lscpu
lscpu -e=CPU,CORE,SOCKET,ONLINE
taskset -pc $$
sha256sum build/frobenius-final/hybrid-sat build/frobenius-reference/kissat
build/frobenius-reference/kissat --version
git worktree add -b perf/ryzen-7600 "../sat-solver-ryzen7600" HEAD
cd "../sat-solver-ryzen7600"
mkdir -p build/frobenius-final build/frobenius-reference .deps results/ryzen7600
cp -a "$copy_root/build/frobenius-final/hybrid-sat" build/frobenius-final/
cp -a "$copy_root/build/frobenius-reference/." build/frobenius-reference/
ln -s "$copy_root/.deps/lukehutch-SAT-benchmarks" .deps/lukehutch-SAT-benchmarks
python3 tools/bench/frobenius.py prepare
~~~

`prepare` verifies all 94 inputs against the versioned manifest. If the upstream checkout is absent, obtain the pinned public repository. If the Intel binaries are unavailable or incompatible with runtime libraries, rebuild the corresponding source and label the result as a rebuild. The identical-binary comparison remains open in that case. The Ryzen baseline can still use reproducible local builds. [Input manifest](benchmarks/frobenius/manifest.json) · [Pinned upstream checkout](https://github.com/lukehutch/SAT-benchmarks/tree/96b57c7b7e3ed8261f5b647f6253edf97d0c2528)

## M34 · Measure the hardware and local rebuild before changing the solver

1. **Transferred binaries.** Use the copied, verified binaries for the short SHA test below. After a smoke test, run a direct 60 s pair on the 12-bit CNF. Compare each solver with its matching Intel result.
2. **Fresh build.** Build the pinned dependencies and both CMake presets in the new worktree. CMake caches from the transfer may hold absolute Intel paths. Save the compiler, effective flags from `compile_commands.json`, source revision, and binary hash. Before later builds, freeze the unchanged local release at `build/ryzen7600-baseline/hybrid-sat`. Repeat the same short tests with it and use this exact Ryzen baseline in all development comparisons.
3. **Identify Kissat builds.** Transferred Kissat 4.0.4 is the fixed reference. For an additional native comparison, build Kissat 4.0.4 with a documented toolchain and hash it. The current runner identifies Kissat at a fixed path and checks the old manifest hash. It treats an arbitrary executable as Hybrid. If a second native Kissat build is needed, give it an explicit backend role and an artifact manifest while retaining the anchor hash. The mixed suite also needs the verifiers and current build record for `build/release/hybrid-sat`. [Runner](tools/bench/frobenius.py) · [Build verification](tools/bench/run.py) · [Build guide](README.md)

Run these examples in one Bash session after setting `SAT_CPU` to the M33 logical CPU. Use distinct output directories for each configuration and revision.

~~~bash
: "${SAT_CPU:?Set SAT_CPU to the benchmark logical CPU}"
out=results/ryzen7600
old='frozen build/frobenius-final/hybrid-sat --frobenius=adaptive'
ref='kissat kissat'
bench=(taskset -c "$SAT_CPU" python3 tools/bench/frobenius.py run)

"${bench[@]}" cnf "$out/copied-fast" 2 8 11 --cpu "$SAT_CPU" --timeout 10 --repetitions 3 --variant "$old" --variant "$ref"
"${bench[@]}" cnf "$out/copied-k12" 12 --cpu "$SAT_CPU" --timeout 60 --repetitions 3 --variant "$old" --variant "$ref"

python3 tools/build_deps.py --jobs 6
cmake --preset release && cmake --build --preset release && ctest --preset release
cmake --preset debug && cmake --build --preset debug && ctest --preset debug
mkdir -p build/ryzen7600-baseline
cp -a build/release/hybrid-sat build/release/candidate-build.json build/ryzen7600-baseline/
base='ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive'
"${bench[@]}" cnf "$out/rebuilt-fast" 2 8 11 12 --cpu "$SAT_CPU" --timeout 60 --repetitions 3 --variant "$base" --variant "$ref"
"${bench[@]}" aig "$out/baseline-frontier-aig" 16 20 21 --cpu "$SAT_CPU" --timeout 10 --repetitions 1 --variant "$base"
"${bench[@]}" cnf "$out/baseline-frontier-cnf" 16 20 21 --cpu "$SAT_CPU" --timeout 10 --repetitions 1 --variant "$base"
"${bench[@]}" mixed "$out/baseline-mixed" --cpu "$SAT_CPU" --timeout 30 --repetitions 1 --variant "$base" --variant "$ref"
~~~

**Acceptance criteria.** Record hardware, both builds, input hashes, verified models and proofs, wall time with and without verification, and trial variability. For large differences, first inspect the flags, binary role, selected kernel, and throttling. Obtain the complete 300 s baseline with Kissat by final scoring. Use short trials during development.

## Experiment rules for M35–M41

- Give each hypothesis an independent switch or diagnostic mode. Compare the candidate with the experiment on and off, and against the frozen Ryzen baseline. For CNF comparisons, run both solvers on identical bytes in the same session. Use AIG times for direct AIG comparisons. Include conversion when starting Kissat from AIG.
- Use public 8-, 12-, 16-, 20-, 21-, 22-, and 24-bit cases, relevant mixed cases, and fresh messages with varied free bit positions and early, middle, and late witnesses. Before tuning thresholds, add a separate set of new holdout seeds starting at 21 bits. Encode corresponding CNFs deterministically, retain the DIMACS mapping of free bits, and freeze controls with permuted IDs. Keep the existing manifests and M21–M32 regressions. The public nonce, filenames, and sibling representations are outside the solver input. [Generator](tools/bench/frobenius_fresh.py) · [Existing controls](benchmarks/frobenius/fresh.json)
- Budget about 10 s per pilot run and five core-minutes per variant. Require at least three alternating pairs, or eleven for close or very short runs. For short pilots report only bounds supported by the 10 or 60 s run. Treat invalid models, invalid proofs, or differing kernel results as correctness failures. When a complete pilot misses its criterion, record the outcome and continue with the next independent hypothesis.

## M35 · Separate the 20-bit cap from search time

Add a configurable cap on free support to adaptive search. Start at 21–24 bits with the existing 200–900 ms budget and AVX2. Expose the option for AIG and for circuits recovered from CNF. Record free support, actual stop reason, tested assignments, time in the kernel, and subsequent CDCL time. Test zero free bits, partial batches, assumptions, and large shifts. Materialize the search space a batch at a time. [Search limit](src/circuit/packed.cpp) · [CNF entry point](src/circuit/recover.cpp)

**Acceptance criteria.** Confirm actual kernel work at 21 and 22 bits. Aim for a checked witness within 10 s on at least one previously open public or fresh case. A new stop at the time limit provides a measurement for M36.

## M36 · Allocate search time by observed throughput

Keep the M35 support cap and AVX2. Compare the existing budget with values such as 2, 5, and 15 s under the same, sufficiently large external limit. Estimate costs from the first batches and retain their progress. Compare high-coverage, small-support formulas with partial and unstructured CNFs. Check the estimate on fixed intervals and witnesses spread through the search order. Fall back to the complete solver when time runs out. Exhausting a partial search supplies no UNSAT certificate.

**Acceptance criteria.** Verify at least two additional widths relative to the desktop baseline or reduce PAR-2 by at least 25% on the predefined boundary set. Controls must keep at least the same coverage with at most 5% higher PAR-2. Include unsuccessful search effort in the timing.

## M37 · Implement a portable AVX-512 comparison

In the existing eight-word block, AVX2 processes the same 512 assignments in two 256-bit halves. Add an AVX512F kernel using one ZMM register per block. Start with the same operations, data structures, order, grouping, and block width. Make AVX2 and AVX-512 forceable on the CNF recovery path, which currently selects its kernel internally. Log requested and actual kernels. Example flags are `--packed-kernel=avx512` and `avx512-grouped`. [Existing kernel](src/circuit/packed.cpp) · [CLI](src/main.cpp)

Compile the AVX-512 code with a function-local target or in a separate translation unit. Check CPU and OS support for all used extensions, including ZMM and mask state, before dispatch. Keep a generic startup path, AVX2, and scalar fallback. Report when diagnostics force a missing ISA. A global `-march=native` would compromise the comparison and binary portability.

**Acceptance criteria.** Differentially check exhaustive small DAGs, inverted gates, constants, MUX, partial groups, exact budget boundaries, and witness reconstruction against the portable kernel. Require identical output masks on equal intervals. Check the optimized instructions for the intended YMM and ZMM operations. Test automatic fallback at least with AVX-512 selection disabled. Cross-check the portable binary on Intel if available.

## M38 · Measure AVX2, AVX-512, and ternary logic on Zen 4

Start with fixed intervals on public and fresh 16–24-bit circuits, independent of witness position or the adaptive clock. Record matching checksums or witness masks. Pair grouped with grouped and ungrouped with ungrouped. Add one variant using `VPTERNLOG` for an applicable selection or Boolean combination. With `AVX512VL`, include a 256-bit EVEX control to compare the instruction independently of register width. Exhaustively check truth tables and operand order.

Record assignments per second, nanoseconds per assignment, setup and search time, verified CLI time, and RSS. If available, measure clocks, cycles, instructions, and cache misses with `perf stat` in separate diagnostic runs. Rotate variant order. Use normal witness checking and identical budget policies to measure the winner at 12, 20, 21, and 24 bits.

**Acceptance criteria.** Select AVX-512 automatically in a region only when at least two fresh cases show at least 15% higher kernel throughput and 10% lower end-to-end solver time, or an additional verified case, with no relevant control regression. Below the threshold keep it optional or reject it. Report a microkernel-only gain together with its contribution to total time.

## M39 · Reduce fixed setup costs for small CNFs

At 2, 8, 12, and 16 bits, profile parsing, clause indexing, recognition, orientation, topological order, coverage, model extension, and checking. Address the largest measured cost. Initial hypotheses are repeated passes over the same clauses and temporary allocation. Test a reusable compact index and preallocated storage independently. Keep full verification against original clauses. Controls include permuted IDs, shuffled clauses, contradictory residuals, and ordinary CNFs without recoverable circuits. [Recovery](src/circuit/recover.cpp) · [Recognized 12-bit definitions](benchmarks/frobenius/m26.md)

**Acceptance criteria.** Save at least 25% in cold total time at 8 and 12 bits with the same kernel, confirmed on at least two fresh inputs. Recompute the Kissat advantage and the remaining gap to both Frobenius revisions. Keep the timing boundary constant.

## M40 · Address the remaining bottleneck at high widths

Start with 21–24 bits on the best version. Then increase width toward 32 while the preset budget still permits useful runs. If the kernel is memory-bound, test grouped evaluation with better operand locality and shorter lifetimes against the same gate sequence. If Boolean work dominates, fuse a small recurring gate combination and compare it using the same storage layout. Use M23 and M27 as controls. The earlier word recognizer found no usable word group in the public SHA circuit. Demonstrate real pattern coverage before revisiting word optimization. [M23](benchmarks/frobenius/m23.md) · [M27](benchmarks/frobenius/m27.md)

**Acceptance criteria.** Verify an additional width at the same limit or deliver at least 20% higher throughput with lower total time on fresh large circuits. Label a 32-bit runtime projection as an estimate. Count a 32-bit solution after verification.

## M41 · Freeze selection and protect mixed-suite performance

Use setup cost, free support, and measured throughput to choose a simple policy for portable, AVX2, AVX-512, and CDCL fallback paths. Tune on development cases, then freeze the revision and profile before opening the new holdouts. On the 30 mixed CNFs, check the 29 cases solved on Intel, especially XOR and multiplier proofs, and any gain on the unresolved SHA UNSAT case. Use the measured Ryzen baseline as the primary reference. Retain independent switches. [Earlier selection decision](benchmarks/frobenius/m32.md)

**Acceptance criteria.** Preserve or improve verified coverage on desktop controls with at most 5% higher summed PAR-2. Aim for at least 24/32 verified public SHA CNFs and a confirmed gain on new holdouts. A specialized advantage may be released as a named profile.

## M42 · Final measurement and handoff

Use a new results directory. Here `candidate` denotes the frozen release in `build/release`. Record the build hash before the run and leave that build untouched until export. Include the M34 desktop baseline in the full CNF and AIG series unless a complete matching baseline already exists.

~~~bash
winner='ryzen-final candidate --frobenius=ryzen'
"${bench[@]}" cnf "$out/final-cnf" --cpu "$SAT_CPU" --timeout 300 --repetitions 1 --stop 3 --variant "$base" --variant "$winner" --variant "$ref"
"${bench[@]}" aig "$out/final-aig" --cpu "$SAT_CPU" --timeout 300 --repetitions 1 --stop 3 --variant "$base" --variant "$winner"
"${bench[@]}" mixed "$out/final-mixed" --cpu "$SAT_CPU" --timeout 30 --repetitions 1 --variant "$winner" --variant "$ref"
python3 tools/bench/frobenius.py export "$out/final-trials.csv" "$out/final-cnf" "$out/final-aig" "$out/final-mixed"
~~~

- Stop each SHA variant after three consecutive timeouts and label higher cases as skipped. Score timeouts and rule-skipped SHA cases at 600 s PAR-2 and mixed-suite timeouts at 60 s. Check SAT models against the original CNF or AIG and recompute the SHA digest. Independently verify UNSAT certificates. Report solver, checker, and combined time.
- For jointly verified CNFs, calculate `S = t(Kissat 7600) / t(Hybrid 7600)`. Estimate the remaining gap as `(t(author Kissat) / t(author Frobenius)) / S` only for matched measurements. Identify both published commits. Use measured timeout bounds and omit a time for skipped trials. For AIG, compare direct AIG times with hardware labels. [Tweet table](https://github.com/lukehutch/SAT-benchmarks/blob/3206f869d2c591ee3630535b2dc797ea13150475/sha256-64r-nonce-scaling/README.md) · [Later table](https://github.com/lukehutch/SAT-benchmarks/blob/96b57c7b7e3ed8261f5b647f6253edf97d0c2528/sha256-64r-nonce-scaling/README.md)
- Version a Ryzen report with per-trial times, wins and denominators, median paired factors, coverage, and PAR-2 per suite. Quantify the identical binary on Intel and Ryzen, the older and newer solver on Ryzen, and AVX2 and AVX-512 in the same Ryzen build. Use measured Intel results for claims about changes on Intel. Parameterize the report generator or build a separate Ryzen report from the desktop CSVs. [Earlier report generator](tools/bench/frobenius_summary.py)
- Record revision, binary hash, complete commands, selection decision, and known limits for each milestone. Keep raw logs, verifier output, and resumable data under `results/ryzen7600/`. Finish with Release and sanitizer tests and a short reproduction guide from checkout to a verified result table. [Desktop report](benchmarks/frobenius/ryzen7600.md) · [Reproduction guide](benchmarks/frobenius/ryzen7600-reproduce.md)
