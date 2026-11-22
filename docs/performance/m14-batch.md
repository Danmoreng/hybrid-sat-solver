# M14 · Fresh solver state in a shared process

`hybrid-sat --batch MANIFEST NEW_OUTPUT_DIRECTORY` reads one input path per line, followed by optional tab-separated CLI argument tokens. Paths are interpreted relative to the working directory. Each job gets a fresh solver and separate numbered directory containing its model/status, diagnostic output and proof file. The manifest can mix SAT and UNSAT files, assumption scopes and proof modes. The batch continues past a bad input, records that job's exit status, and exits with status 2 if any job fails. The parent output directory must be new.

```text
cold-short.cnf
scoped.cnf	--assume	-3
next.cnf
```

The 10-case cold list was shuffled for each of eleven repeats. The same order ran through separate frozen processes, separate current processes and a single current batch. All 330 outcomes agreed and were independently verified. The fixed core was CPU 4. The solver caps were 30 seconds per isolated call and 30 seconds for the entire batch, with 6,930 total solver core-seconds budgeted. Checkers received 180 seconds per result.

| Profile | Median solver per list (ms) | Median solver and all checks per list (ms) |
| --- | ---: | ---: |
| Frozen isolated CLI | 49.293 | 915.866 |
| Current isolated CLI | 49.989 | 915.708 |
| Current batch CLI | 13.755 | 881.022 |

Batch throughput improved **3.63×** at the solver stage over separate processes on the same build and **3.58×** over the frozen release. Including separate validation, throughput improved **1.04×**. Independent checking accounts for most of the remaining time. This passes the 2× solver-stage target and is available by explicit batch invocation. [Locked schedule](../../benchmarks/performance/m14-batch.json) · [All 33 group records](m14-batch-groups.csv)

Correctness tests check complete models and successful original-byte proofs under distinct assumptions, an invalid input followed by a valid query, an unsupported reuse of an existing output directory, and the same jobs in reverse order. The ordinary and batch CLI exercise the same solve entry point.

```sh
cp benchmarks/performance/m14-batch.json results/m12/analogue/performance-m14-batch.json
python3 tools/bench/performance_batch.py results/m12/analogue/performance-m14-batch.json \
  results/performance-m14-batch --baseline build/performance/base/hybrid-sat --cpu 4
```
