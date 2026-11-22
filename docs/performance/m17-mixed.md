# M17 · Mixed CNF circuit recovery

The previous signed-AND scan requires a complete gate cover and at most 17 inputs. The new profiles are independently selectable. They share that AND scan and keep the exact original formula for verification.

- `--cnf-circuit=xor` adds complete three-variable parity tables to the DAG.
- `--cnf-circuit=mux` also pairs the complementary selector branches of complete four-clause multiplexer definitions. Complete parity tables stay with the XOR recognizer.
- `--cnf-circuit=cone` tries the same mixed DAG. If a complete small circuit is unavailable, it can simulate a single bounded cone and pass only its original input literals as preferred CDCL phases.

An ascending variable order is used for candidate directions when the recognized AND definitions strongly support it. The unordered path checks for newly introduced cycles with a bounded traversal. Fully covered instances are simulated and their complete models are checked against all clauses. The cone phase acts on the unchanged original problem. Residual clauses and proof checking retain their original scope.

The locked suite includes fresh XOR and multiplexer circuits, two optimized source-to-CNF reduced-hash queries, and partial, missing-definition, cyclic and residual-contradiction cases. Every circuit or control was tested both in its emitted order and under a signed variable permutation with shuffled clause and literal order. The optimized queries were generated and encoded using the frozen implementation before the experiment. All runs used CPU 4, eleven mixed-order repetitions, a 30-second solver allowance and a separate 180-second checker limit.

## Measurements

| Profile | 12 target cases PAR-2 (s) | Six control cases PAR-2 (ms) | Verified packed witnesses | Partial hints |
| --- | ---: | ---: | ---: | ---: |
| Frozen signed AND | 6.3627 | 33.83 | 0 | 0 |
| Ordinary current | 6.3620 | 34.35 | 0 | 0 |
| Additional XOR | 5.9849 | 37.01 | 22 | 0 |
| Additional multiplexer | 2.6906 | 38.15 | 55 | 0 |
| Additional cone hints | 2.6883 | 38.27 | 55 | 99 |

All 1,144 outcomes were independently verified, with 1,012 SAT and 132 UNSAT trial results. The three-round original-order query fell from 408.28 to 10.36 ms with XOR recovery and from 472.52 to 73.15 ms including its check. The four-round original-order query contained 924 parity and 32 multiplexer definitions. With multiplexer recovery its solver median fell from 3,321.98 to 15.61 ms and its checked total fell from 3,392.15 to 85.92 ms. Both permuted queries fell back to plain or parity CDCL with checked results.

Multiplexer recovery exceeds the 25% target on the fixed target set. The control score increased by about 13% from frozen, and partial hints gave no material aggregate gain beyond complete recovery. The profiles remain explicit. Controls with a missing definition or cycle went through the full solver. Both signed versions of the residual contradiction verified UNSAT. Release and ASan/UBSan passed all twelve tests. [Locked schedule](../../benchmarks/performance/m17-mixed.json) · [Trial rows](m17-trials.csv) · [Per-case comparisons](m17-comparisons.md)

```sh
python3 tools/bench/performance_mixed.py build/performance/m17-locked \
  --baseline build/performance/base/hybrid-sat
cmp benchmarks/performance/m17-mixed.json build/performance/m17-locked/manifest.json
python3 tools/bench/performance.py run build/performance/m17-locked/manifest.json \
  results/performance-m17 --baseline build/performance/base/hybrid-sat --cpu 4
```
