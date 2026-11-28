# SHA search order, early AIG code generation, and fixed-work throughput

The combined solver verified **32/32 public CNFs and 32/32 public AIGs in each search order** on a Ryzen 5 7600. Ascending is the default. The opt-in early AIG profile reduced the public 18-bit cold solve from **187.6 to 85.4 ms**, and all four fresh 18–19-bit AIGs improved in both orders.

[![Cold verified SHA-256 solve times and fixed-work throughput on the Ryzen 5 7600](search-order.png)](search-order.svg)

All solver trials ran on logical CPU 5. The frozen reference took 67.571 s on public CNF32 and 68.580 s on public AIG32, with verified original models and SHA-256 digests. The paired public chart uses the search-order build with the combined flags. The crossover and fixed-work trials use the final Release build. Both executable hashes are frozen. The chart gives the separately measured solver wall time and evaluator throughput. The Frobenius lines are author-reported solve times on a Ryzen 9 5950X. The 300 s solver and 180 s checker allowances are separate. [Frozen configurations](freeze.json) · [Public trial rows](public-solves.csv) · [Control and fresh trials](controls-and-fresh.csv) · [Fixed-work rows](fixed-work.csv)

## Search order

`--packed-search-order=bit-reversed` reverses the map from counter bits to genuinely free inputs after support filtering and pinning. It works independently of `--packed-order`, which schedules gates. Interval starts and counts are expressed in the selected counter coordinates. The solver reports the original input corresponding to each bit and the counter of the first witness. The assignment count includes the whole examined batch containing the witness, up to the domain boundary.

The measured assignment counts at these public checkpoints were identical for CNF and AIG. Predicted ranks from the public nonce matched the evaluator's batch-rounded work at widths 9–32.

| Unknown bits | Ascending assignments | Bit-reversed assignments |
| ---: | ---: | ---: |
| 25 | 3,635,712 | 20,659,712 |
| 29 | 506,952,192 | 330,554,880 |
| 30 | 506,952,192 | 661,109,760 |
| 31 | 506,952,192 | 1,322,219,520 |
| 32 | 2,654,435,840 | 2,644,438,528 |

On the unconditioned holdout, ascending won 17 and bit-reversed won 19 of the 36 SHA representation pairs. All 72 SHA runs and all six multi-witness runs passed the independent model checks. There were no timeouts. Source families group the direct AIG, canonical CNF and renamed CNF representations at each tested width.

| Fresh nonce seed | Ascending wins | Reversed wins | Median reversed minus ascending (ms) | Slowest ascending / reversed solve (s) |
| ---: | ---: | ---: | ---: | ---: |
| 409801 | 8 | 4 | +24.5 | 7.21 / 4.68 |
| 409802 | 2 | 10 | -45.6 | 13.78 / 6.74 |
| 409803 | 7 | 5 | +30.3 | 8.68 / 9.01 |

The runtime advantage changed with the seed and width. For a uniformly distributed unique witness, a fixed permutation preserves the distribution of its rank. The data therefore supports ascending as the default.

## Early AIG code generation

On eligible direct AIG queries with `--copt=auto`, `--packed-aig-crossover=early-jit --packed-aig-fuse=auto` applies the experimental rule at 18–19 free inputs. Cones with at least 120,000 live gates rewrite and generate AVX-512 code earlier. Automatic cut planning is skipped at these widths. Smaller cones may benefit from skipping cuts alone, as the adder/MUX did. Explicit rewrite, fusion, kernel and ISA choices remain authoritative. The experiment retains normal proof, deadline, generated-code allocation and fallback paths.

All medians use five rotated cold processes per cell. Early and late refer to where the generator placed the witness in **ascending** order. The median of solver wall time includes runtime startup and output. Checker time is recorded separately.

| AIG case | Ascending combined → early (ms) | Bit-reversed combined → early (ms) |
| --- | ---: | ---: |
| Public 18-bit | 187.6 → 85.4 | 158.8 → 79.0 |
| Public 19-bit | 159.8 → 111.2 | 135.0 → 96.2 |
| Fresh 18-bit, early | 122.9 → 72.1 | 135.7 → 75.6 |
| Fresh 18-bit, late | 192.1 → 88.0 | 118.5 → 70.7 |
| Fresh 19-bit, early | 112.8 → 80.3 | 158.7 → 110.0 |
| Fresh 19-bit, late | 165.0 → 115.2 | 120.7 → 84.4 |
| 19-input adder/MUX | 37.9 → 12.6 | 38.3 → 12.5 |

On public AIG18, median planning fell from 77.2 to 4.5 ms, including the removal of 61.3 ms of cut planning. Evaluation fell from 96.0 to 21.1 ms for the same 227,840 assignments. The early profile added 45.9 ms of rewrite work and spent 2.5 ms generating 2,493,066 bytes of AVX-512 code. Code generation and cut planning are part of the reported plan time. The five paired timings at each tested 18–19-bit SHA input had non-overlapping ranges in both search orders. The 17-, 20-, and 21-bit controls used the combined route, with median shifts within 1.9 ms.

In the factorial control, rewriting and JIT with both cuts reduced AIG18 evaluation to 12.2 ms but took 97.7 ms overall. The unreduced AIG exceeded the generated evaluator's instruction bound and ran on the interpreter. Bypassing cuts with the interpreter alone took 129.3 ms. These results support exposing the early JIT rule for the tested 18–19-bit direct AIG workload. The default profile is combined.

## Fixed-work evaluator throughput

664 of 664 fixed-work trials completed with the independent order-specific hit counts and 64-bit checksums. Sixteen witness-centered runs checked that the interval continued after finding the known witness. The throughput denominator is evaluator time and every interval runs to its end, including after a hit.

| Assignments per interval | Unknown bits | Input | Variant | Executed evaluator | M assignments/s (min–max) |
| ---: | ---: | --- | --- | --- | ---: |
| 65,536 | 18 | AIG | ascending | Interpreted AVX2 | 2.37 (2.31–2.40) |
| 65,536 | 18 | AIG | early-ascending | Generated AVX-512 | 10.65 (10.05–10.78) |
| 8,388,608 | 32 | CNF | ascending | Generated AVX-512 | 39.46 (39.20–39.85) |
| 8,388,608 | 32 | CNF | bit-reversed | Generated AVX-512 | 39.69 (39.57–39.81) |
| 8,388,608 | 32 | AIG | ascending | Generated AVX-512 | 39.21 (39.12–39.35) |
| 8,388,608 | 32 | AIG | bit-reversed | Generated AVX-512 | 39.07 (38.96–39.32) |
| 134,217,728 | 32 | CNF | ascending | Generated AVX-512 | 39.59 (39.36–39.67) |
| 134,217,728 | 32 | CNF | bit-reversed | Generated AVX-512 | 39.36 (39.12–39.74) |
| 134,217,728 | 32 | AIG | ascending | Generated AVX-512 | 39.00 (38.84–39.52) |
| 134,217,728 | 32 | AIG | bit-reversed | Generated AVX-512 | 39.00 (38.51–39.27) |

The final Release executable also completed a separate production-default rerun with 32/32 verified CNFs and 32/32 verified AIGs. The 32-bit cold solves took 66.610 s for CNF and 68.193 s for AIG. All 28 repeated public checkpoint runs verified. The Release and ASan/UBSan suites each passed 13/13 test targets.

## Reproduction

Prepare the pinned public inputs and the post-release holdout, including the 19-input adder/MUX. Use logical CPU 5 on the reference Ryzen 5 7600 and reserve its SMT sibling, CPU 11. See the [corpus lock](../frobenius/README.md) and [combined profile reproduction](../gemini-followup/README.md).

```bash
cmake --build --preset release
ctest --preset release
cmake --build --preset debug
ctest --preset debug
solver=build/release/hybrid-sat
out=results/astra-search-reproduction
python3 tools/bench/astra_search_inputs.py "$out"
python3 tools/bench/astra_search_study.py ladders "$solver" "$out/ladders"
python3 tools/bench/astra_search_study.py ladders "$solver" "$out/production-verification" --production-default
python3 tools/bench/astra_search_study.py fresh-order "$solver" "$out/fresh-order-runs" --inputs "$out/fresh-order.json"
python3 tools/bench/astra_search_study.py crossover "$solver" "$out/crossover-runs" --inputs "$out/fresh-crossover.json" --repetitions 5
```

The input helper uses the pinned Rust SHA generator and checks each generated file against the locked manifest. Pass `--generator` to supply the executable from another directory. The solver runner uses the 300-second public solver limit and 180-second checker limit. Each trial subdirectory contains its `trial.json` and solver and checker logs. A resumed run checks the entire saved trial configuration before loading it. The [combined-profile lock](../gemini-followup/freeze.json) identifies the reference executable for the runner's `reference` and `control` phases.

For example, rerun the first 8,388,608-assignment AIG window at width 32:

```bash
python3 tools/bench/gemini_jit_intervals.py "$out/interval-aig32-15013" \
  --profile production --track aig --width 32 --cpu 5 --start 15013 --count 8388608 --repetitions 3 \
  --variant "ascending $solver --packed-search-order=ascending" \
  --variant "bit-reversed $solver --packed-search-order=bit-reversed"
```

Use the starts, work counts and repetitions in the freeze to reproduce the other windows. For DIMACS, the runner selects the explicit large-circuit recovery route. The interval CSV has one cohort configuration ID per set of rotated trials and includes the order-specific witness fingerprints and selected counter-to-input map for each order. To replay a witness-centered control, omit `--start`, pass one order and require `--hits 1`. The `forced-comparison` rows use `--profile forced`, which explicitly selects AVX-512 code generation and the locality schedule. The experimental short AIG rows add `--packed-aig-crossover=early-jit --packed-aig-fuse=auto`.

```bash
assets=benchmarks/astra-search-order
python3 tools/bench/astra_search_chart.py "$assets/search-order.svg" \
  --solves "$assets/public-solves.csv" --intervals "$assets/fixed-work.csv"
rsvg-convert --width 2712 --output "$assets/search-order.png" "$assets/search-order.svg"
```

The chart checks every plotted solve for a verified original-input digest and every plotted throughput sample against its assignment count, order-specific hit count, checksum and evaluator time. Throughput points show the median and minimum–maximum across rotated cold processes at two counter windows. Figures use the published Frobenius solve times as a hardware-labeled reference. All throughput rows come from the Ryzen 5 7600.
