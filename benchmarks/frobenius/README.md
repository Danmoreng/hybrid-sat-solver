# Frobenius Benchmark Baseline for M21–M32

The starting build from `17369d0` and Kissat 4.0.4 were saved under `build/frobenius-reference/` before the first rebuild. The [manifest](manifest.json) records hashes, build options, and 94 public inputs. The original SHA and 30-case runs used several physical cores in part. The four [isolated Kissat controls](baseline-kissat-pairs.csv) ran sequentially on CPU 4 of the Intel Core i7-8750H. CPU 10 is its SMT sibling. Paired comparisons in this series used CPU 4 and alternated variant order by case.

| Historical measurement | Hybrid-SAT | Kissat | Frobenius |
|---|---:|---:|---:|
| SHA CNF, 300 s | 15/32 | 15/32 on the author's machine | 32/32 |
| SHA AIG, 300 s | 14/32 | | 32/32 |
| SHA CNF, 12 bits, isolated | 7.355 s | 42.148 s locally | 109.71 / 43.27 ms on the author's machine |
| Mixed CNFs, 30 s | 22/30, PAR-2 510.03 s | 24/30, PAR-2 415.56 s | |

The published SHA times are from the Ryzen 9 5950X. Both published SHA tables use the same inputs. Eleven mixed cases have a different variable count from the earlier table. [Individual SHA values](baseline-sha.csv) · [Mixed CNFs](baseline-mixed.csv)

The public inputs and published Frobenius values come from Luke Hutchison's SAT-benchmarks project. The runner fetches the benchmark inputs from the pinned checkout. [Pinned benchmark source](https://github.com/lukehutch/SAT-benchmarks/tree/96b57c7b7e3ed8261f5b647f6253edf97d0c2528) · [Upstream MIT license](UPSTREAM-LICENSE)

## Reproduction

```sh
python3 tools/bench/frobenius.py prepare
python3 tools/bench/frobenius.py run aig results/frobenius-m21-m32/example 2 8 11 12 14 \
  --timeout 10 --cpu 4 --repetitions 3 --variant 'release reference' \
  --variant 'candidate candidate --packed=timed' --variant 'kissat kissat'
```

`prepare` reads the compressed Git blobs at the pinned commit. To compare on the published CNF bytes, replace `aig` with `cnf` and remove the AIG-specific flag. Both solvers in `mixed` produce independently checkable UNSAT proofs. `fresh` uses inputs generated with `python3 tools/bench/frobenius_fresh.py` and Rust 1.93.1. Fresh cases are split into development and control groups. Model checking and SHA digest verification are timed separately. When Kissat starts from AIG, conversion counts toward solver time. Repeat the same invocation to resume an existing run. In the long series, `--stop 3` records higher cases as skipped once a variant has three consecutive timeouts.

## Decisions and Final Measurements

[Final report](final.md) · [Verified final trials](final-trials.csv)

| Experiment | Decision |
|---|---|
| [M21](m21.md) Time-bounded AIG search | Adopted in the Frobenius profile |
| [M22](m22.md) Early AIG evaluation | Rejected |
| [M23](m23.md) Compact storage | Scalar variant rejected, grouping carried forward to M24 |
| [M24](m24.md) AVX2 kernel | Optional, with CPU detection and portable fallback in the profile |
| [M25](m25.md) Prefix blocks | Rejected |
| [M26](m26.md) Large CNF recovery | Adopted in the Frobenius profile |
| [M27](m27.md) Word operations | Rejected |
| [M28](m28.md) Output propagation and batch masks | Rejected |
| [M29](m29.md) Affine back substitution | Sparse kernel adopted, packed kernel optional |
| [M30](m30.md) Degree-two certificates | Existing option enabled in the profile |
| [M31](m31.md) Arithmetic CNF proof | Adopted in the Frobenius profile |
| [M32](m32.md) Budget allocation | Adopted as an opt-in profile |

Run the frozen final build on CPU 4 with one repetition per input.

```sh
candidate='adaptive build/frobenius-final/hybrid-sat --frobenius=adaptive'
out=results/frobenius-m21-m32
taskset -c 4 python3 tools/bench/frobenius.py run mixed "$out/final-mixed" \
  --timeout 30 --repetitions 1 --variant "$candidate" --variant 'kissat kissat'
taskset -c 4 python3 tools/bench/frobenius.py run cnf "$out/final-cnf" \
  --timeout 300 --repetitions 1 --stop 3 --variant "$candidate"
taskset -c 4 python3 tools/bench/frobenius.py run aig "$out/final-aig" \
  --timeout 300 --repetitions 1 --stop 3 --variant "$candidate"
taskset -c 4 python3 tools/bench/frobenius.py run cnf "$out/final-kissat" \
  1 3 4 5 6 7 9 10 $(seq 13 32) --timeout 300 --repetitions 1 --stop 3 --variant 'kissat kissat'
taskset -c 4 python3 tools/bench/frobenius.py run cnf "$out/final-kissat-fast" \
  2 8 11 --timeout 300 --repetitions 3 --variant 'kissat kissat'
python3 tools/bench/frobenius.py export benchmarks/frobenius/final-trials.csv \
  "$out"/final-{mixed,cnf,aig,kissat,kissat-fast}
python3 tools/bench/frobenius_summary.py benchmarks/frobenius/final-trials.csv benchmarks/frobenius/final.md
```

The 12-bit Kissat value comes from the direct M26 pair. The short 2-, 8-, and 11-bit runs add checker times to the isolated baseline. The exported CSV includes source and binary hashes, verification and total times, and diagnostics.
