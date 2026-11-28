# Gemini follow-up after M56

The frozen M56 source is `99ef45f8` and the published results are at `a4c6072`. The reference executable has SHA-256 `09e7b72d01abab4890ee9191971d5b63c601146624afd2479af84976f578240f`. The original profiles, coverage and per-input timings are preserved. [M56 benchmark record](../frontier32/README.md)

## Shuffled CNF recovery

The selector preserves successful prefix matches and explicit recovery options. An eligible plain CNF can qualify after a prefix miss if it has at least 128 clauses, at least one unit, at least 16 binary clauses and at least 1% binary clauses. At least 90% of clauses must have width two through four, at most 5% may have width above four, and the presence of an empty clause disqualifies the formula. One in 64 unsigned triple or quadruple supports is selected by a fixed hash. Recovery requires at least eight complete parity supports and at least one complete parity support per eight sampled supports. A sample with more than 4,096 distinct supports is rejected. Complementary masks alone cannot trigger recovery.

All development trials ran on logical CPU 5. The frozen M56 prefix timed out on the three shuffled inputs under a 12-second diagnostic cap. The experimental prefix mode timed out on all three at eight seconds in each of three repeats. The table gives process wall time in seconds. Shape and sampled times are medians with the full three-trial range.

| Shuffled case | M56 forced | Shape-only median (range) | Sampled median (range) |
| --- | ---: | ---: | ---: |
| h12-middle-935802 | 0.090 | 0.088 (0.088–0.089) | 0.090 (0.089–0.092) |
| h22-early-935805 | 0.123 | 0.124 (0.123–0.125) | 0.126 (0.124–0.126) |
| h26-early-918401 | 0.916 | 0.916 (0.911–0.927) | 0.918 (0.910–0.923) |

Recovery covered all original clauses on the three opened cases and both variable renamings of each. Independent validation checked the original CNF and SHA-256 digest. The sampled scan took about 2 ms on the original shuffles and 3.4 ms on the six renamings. The shape-only selector attempted recovery on both random controls. The sampled selector avoided both attempts and rejected the pure parity control. It spent about 3.8 ms reconstructing the mixed parity control, where 9,602 of 13,502 clauses were covered. The backend returned a verified model for that case.

After freezing the thresholds, both fresh SHA families passed in original, shuffled and shuffled-renamed CNF form. The sampled selector triggered on each of the four shuffled representations. The replay covered 25/25 representations (M56 24/25) and 14/14 representations (M56 13/14), including the two UNSAT certificates, under the original per-suite 75-second and 300-second solver limits. Release and address/undefined-behavior sanitizer tests passed 12/12 each at this checkpoint.

The trial export includes executable and input hashes, flags, validation status, and separate solver and checker times. Prepare both baseline corpora before regenerating the controls. [Selector trials](selector.csv) [Control generator](../../tools/bench/gemini_selector_cases.py) [Post-release inputs](../post-release/README.md) [Frontier inputs](../frontier32/README.md)

## AVX-512 packed search

The emitter counts explicit loads, stores, register copies, folded memory operands, displacement widths, spills and root materialization. The legacy option preserves M56's generated code size. Permuting the operands allows a select's data inputs to forward correctly. That change alone left the public SHA code sizes unchanged. The native tests compare all signed truth rows, repeated inputs, stores across recycled scratch slots and spills through the register boundaries at ZMM7/8 and ZMM15/16.

The next-use allocator keeps up to 28 results live using two separate temporary registers. At 8,388,608 assignments, increasing the register pool from 2 to 4, 8, 16, 24 and 28 improved both public formats. SHA throughput kept improving at 28 despite a high spill count. Short displacements are selected from actual memory operands. Eight centered bases cover most remaining long displacements, with tests at both signed endpoints and above slot 2,048.

The table gives median millions of assignments per second for 134,217,728-assignment witness windows on CPU 3. The schedule is held at M56 locality to isolate the two changes. Each column has three rotated trials. All empty and witness windows agreed on their offsets, hit counts and checksums. An independent calculation from the public nonce and interval boundaries verified all 296 fixed-work fingerprints. The CTest differential also checks partial batches and first-witness order on a two-witness circuit. [Fixed-work trials](jit-intervals.csv)

| Input | M56 | Short addresses | 28 residents | Both |
| --- | ---: | ---: | ---: | ---: |
| CNF32 | 18.47 | 19.32 | 29.89 | 32.56 |
| AIG32 | 18.29 | 18.33 | 32.14 | 33.55 |

The reuse scheduler scores up to twelve ready gates by recent operand use and last use. It reduced spills from 20,152 to 14,907 on CNF32 and from 20,059 to 14,811 on AIG32 with the winning allocator. Generated images shrank to 754,658 and 765,100 bytes. Lowest-free scratch reuse had a small gain on CNF32 and no consistent AIG32 gain in the locality control. The selected profile uses LIFO scratch reuse. The combined Ryzen default applies to AVX-512 searches with at least 26 free inputs and a graph of at least 60,000 nodes. Smaller searches retain the earlier setup path, which avoids the forced JIT variant's 3.1 ms regression on the 19-input AIG adder.

Two cold trials per solver used CPU 5. Each solve visited 2,654,435,840 assignments and produced the same first witness and independently verified digest. The held-out 29-bit SHA controls reached 7.84 s in CNF and 7.57 s in AIG from 16.03 s and 15.87 s respectively. The 19-input CNF adder was effectively unchanged. [Cold and fresh trials](jit-solves.csv)

| Input | M56 median (range), s | Candidate median (range), s | Candidate M assignments/s |
| --- | ---: | ---: | ---: |
| CNF32 | 147.02 (145.04–149.01) | 68.81 (67.71–69.91) | 38.58 |
| AIG32 | 150.65 (148.08–153.22) | 67.90 (67.25–68.55) | 39.09 |

The 33,554,432-assignment PMU runs used CPU 2. User-space instruction-TLB read misses fell from 19.38 million to 2,341 on CNF32 and from 19.11 million to 3,925 on AIG32. Ordinary mappings are used for the selected kernel. [PMU counters](pmu.csv)

On a 31-gate 32-input control, incremental input updates lowered packed time from 5.90 ms to 4.49 ms at fixed work. Batching deadline checks dropped the timed check count from about 1.13 million to 0.22 million and increased work within the 200 ms ceiling. Median work under the cap rose from 579 million to 887 million assignments in the small control. Its evaluation-only forecast stayed near 1.20 s and the extrapolated wall time fell from 1.48 to 0.97 s. The 3,500-gate control kept per-group checks and its roughly 69 s forecast remained calibrated to wall time. The largest measured packed wall time stayed within 0.02 ms of the 200 ms ceiling. The Ryzen default uses batching only for plans of at most 2,048 gates and enough free inputs to cross vector groups. [Loop and setup trials](setup.csv)

## AIG cuts

Truth-table lookup preserved the accepted cuts and the fixed-work fingerprints. Median cut planning fell from 25.89 to 23.62 ms on public AIG18, from 26.07 to 23.72 ms on AIG32, and from 70.21 to 63.95 ms on the unreduced 25-bit SHA control. The bounded-verification variant saved about another 0.3 ms on public AIG32 and skipped 11,183 candidate checks. The default keeps the lookup variant and its original diagnostic counts. Accepted cuts still undergo the separate truth evaluation at the proposed boundary.

The additional cover counts removals after retaining existing MAJ3 and XOR3 operations. On public AIG18/AIG32 it found 342/344 more removable operations, including 165/169 private binary-gate pairs, and zero additional select savings. The unreduced 25-bit SHA graph had 65,869 removable operations, including 3,904 removable with select alone. The unreduced adder had 36,493 removable operations, including 14,596 with select. With forced AVX-512 the generic cut mode enabled code generation on the unreduced SHA control and shortened the 1,048,576-assignment interval from a median 0.599 s to 0.204 s with the new allocator. It regressed the adder and the interpreter cases, so generic and select cuts remain opt-in. The scalar fallback, constants, aliased operands and signed truth tables were checked independently. [AIG cut trials](aig-cuts.csv)

## Startup and backend

Lazy encoding cut the median wall time for direct AIG6/AIG12 from 15.76/16.91 ms to 13.66/14.89 ms. Peak RSS dropped from roughly 38 MiB to 26 MiB in both cases. The medium AIG22 latency was within trial spread. Packed misses, proof queries and CNF export materialize the formula once. Outputs, clause counts and compiled CNF bytes agreed across the eager and lazy controls.

The shared CNF support map reduced the median recovery setup from 49.23 to 43.68 ms on public CNF12 and from 66.22 to 52.65 ms on shuffled h12. The public CNF12 reader fell from 15.48 to 12.82 ms with buffering and bounded reservation. On its proof-bound counterpart, parsing fell from 22.61 to 12.78 ms. Ordinary random controls had mixed whole-process results. The wide public CNF profile selects this reader explicitly. Proof-bound tests produced byte-identical certificates and independent checks passed.

Recovered DIMACS units on undriven inputs are applied before packing. The diagnostic interval's low-order bits follow the variables listed in `packed_input_order`, with fixed signed original literals emitted separately in `packed_fixed_inputs`. Tests include both signs, duplicates, contradictory units, interleaved free inputs and renamed variables. In a public CNF12 variant with two fixed inputs and a repeated unit, free inputs fell from 12 to 10 and assignments before the first witness fell from 2,560 to 1,024. Original CNF and digest checks passed in all 14 trials. The original CNF remains the witness checker and proof fallback.

Sorted XOR records preserve the ordered parity rows, the first original clause ID for each mask, units and the 100,000-clause indexing cap. Extraction on the profiled mixed SHA case fell from 12.17 to 5.13 ms in an isolated run. One paired full SAT control fell from 14.02 to 12.66 ms and emitted the same answer. Proof-bound XOR-rich and ordinary controls produced byte-identical certificates. [Setup and XOR trials](setup.csv)

## Proof experiments

The mixed 16-bit UNSAT case exhausted 65,536 assignments. All 278,309 recovered defining clauses occur in the original. All 3,876 previously uncovered clauses are the two redundant consensus clauses per MUX. Each original model must satisfy the recovered gate definitions and the original units. A binary-tree proof emitted 65,536 leaf blocking clauses and 65,535 sibling clauses, ending at the empty clause. The independent RUP-only verifier accepted the complete original-CNF proof with zero RAT lemmas in 208.636 s. The frozen checker allows 180 seconds, leaving the mixed score at 29/30. Reverse pin order and explicit deletion of completed sibling clauses also exceeded the cap. The original CNF closed by unit propagation on all 128 sampled complete cubes and none of the 96 sampled prefixes of width 10 through 15.

The competition proof probes used the frozen 1 GiB cap and a separate 6,000-conflict stopping point. On public-057 the clausal control produced 1,388,100 bytes against 6,441,103 hybrid bytes. Public-112 produced 527,322 against 1,027,749 bytes. They remained unresolved at that conflict bound, so the size improvement alone cannot justify a policy change. The clausal tests recorded additions and deletions separately. Disabling chronological backtracking reduced proof bytes on some controls, increased them on others and slowed public-140. On a new masked pigeonhole case the smaller clausal proof required 5,206 conflicts, compared with 3,122 for the hybrid proof. Another masked case remained open at the same conflict bound. A third, purely clausal case produced byte-identical proofs with either chronological setting. The selected profile keeps the existing proof policy. [Proof probes](proof-probes.csv)

## Combined confirmation

Combined Release and ASan/UBSan builds passed 13/13 tests each. All 64 public SHA solutions passed the independent original-input and message-digest checks. M56 and the combined candidate visited 2,654,435,840 assignments on each public 32-bit case. The freeze records the tested source, executable, exact flags, input locks and limits. [Combined freeze](freeze.json)

| Public workload | M56 solver time, s | Combined solver time, s | Combined checker time, s | Combined verified |
| --- | ---: | ---: | ---: | ---: |
| CNF32 case | 149.071 | 67.964 | 0.458 | 1/1 |
| AIG32 case | 144.690 | 70.240 | 0.355 | 1/1 |
| CNF 32-case ladder | 255.175 | 119.918 | 14.097 | 32/32 |
| AIG 32-case ladder | 254.162 | 122.779 | 10.873 | 32/32 |

The mixed suite retained 29/30 independently verified results with the original 30-second solver and 180-second checker limits. The 16-bit SHA UNSAT case remains the sole timeout. Both fresh held-out SHA families, with 27 and 29 unknown bits, passed in all four forms per family. The candidate verified 8/8, compared with 4/8 for M56 at 75 seconds. The four shuffled or shuffled-and-renamed CNFs took 1.87–6.11 seconds with the candidate and reached the cap with M56. [Combined per-case trials](confirmation.csv)

The competition suite retained 10/24 independently verified results. All 24 outcomes matched M56 individually. Nine runs reached the original 1 GiB proof limit and five reached the 300-second solver limit. No verified answers differed. [Combined per-case trials](confirmation.csv)

### Reproducing the public runs

Prepare the pinned inputs and build Release. Use logical CPU 5 on the reference Ryzen host. The original limits and executable hashes are part of the freeze. Both commands recheck each original-input hash and run the independent model and digest verifiers. [Frobenius inputs](../frobenius/README.md)

```bash
cmake --build --preset release --parallel
solver=build/release/hybrid-sat
common='--frobenius=ryzen --packed-max-free=32 --packed-frontier --packed-codegen=auto --packed-codegen-forward --packed-wall-ms=300000 --timing'
python3 tools/bench/frobenius.py run cnf results/gemini-reproduced-cnf {1..32} --cpu 5 --timeout 300 --repetitions 1 \
  --variant "candidate $solver $common --cnf-io=buffered-reserved --cnf-recovery-index=compact-support --packed-fuse=both"
python3 tools/bench/frobenius.py run aig results/gemini-reproduced-aig {1..32} --cpu 5 --timeout 300 --repetitions 1 \
  --variant "candidate $solver $common --copt=auto --packed-aig-fuse=both"
python3 tools/bench/gemini_selector_cases.py --confirmation
```

The confirmation generator uses the existing post-release Rust SHA generator. Its manifest records both final SHA families and all eight representation hashes. To repeat a fixed-work comparison, pass each executable and its variant flags to the interval runner. [Confirmation manifest](confirmation-inputs.json) [Interval runner](../../tools/bench/gemini_jit_intervals.py)

The README figure shows Current alongside Kissat, CryptoMiniSat, and the published Frobenius reference. [PNG](ryzen7600-current.png) · [SVG](ryzen7600-current.svg)

```bash
figure=benchmarks/gemini-followup/ryzen7600-current
python3 tools/bench/ryzen_benchmark_chart.py "$figure.svg" --gemini benchmarks/gemini-followup/confirmation.csv
rsvg-convert --width 2712 --output "$figure.png" "$figure.svg"
```
