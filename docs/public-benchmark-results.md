# Public development baseline

The M12 candidate ran with SHA-256 `0a856171d82eee26a97e0aa1e982567c9b29a5f87afb43d142df67449d21f395`. The benchmark tooling and corpus lock were frozen at tree `e290a2bb964c2b96d3215546494cc599f92f1fc7`. The run compared five profiles on the same 24 original CNFs with a 30-second solver limit. The [protocol](public-benchmark-protocol.md) records selection, pinned tool identities, proof policy and CPU assignment. The separate [held-out evaluation](public-confirmation-results.md) covers the other 24 cases.

| Profile | Verified SAT | Verified UNSAT | Solver timeouts | Checker timeouts | Validated PAR-2 sum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Adaptive | 1 | 1 | 22 | 0 | 1339.674 s |
| Hybrid SAT default | 2 | 1 | 21 | 0 | 1286.906 s |
| CaDiCaL with full witness | 2 | 1 | 21 | 0 | 1287.146 s |
| Kissat | 0 | 2 | 21 | 1 | 1343.685 s |
| CryptoMiniSat parity | 1 | 1 | 22 | 0 | 1329.886 s |

The run contains 120 records, 12 verified answers, 107 solver timeouts and one proof-checker timeout. Kissat reported UNSAT on the `scc` input after 10.777 s and generated a 61 MiB proof. DRAT-trim reached its separate 180-second limit, so the trial incurred the normal unverified PAR-2 penalty. Four other profiles independently certified UNSAT on the same input. This does not establish the validity of Kissat's submitted proof. No checker rejected a witness or certificate.

The adaptive selector declined parity on `scc`. The default candidate solved it in 5.619 s and the adaptive profile in 11.817 s. Their independently checked proof sizes were about 50.5 and 125.8 MiB. The default candidate and standalone CaDiCaL also solved the `ntil` input in 14.394 and 14.116 s. The adaptive profile reached the limit there. CryptoMiniSat and Kissat were the only profiles to verify answers on other individual cases. The low solve counts and one run per profile make this a development comparison. The next ablation will isolate certificate format, input binding and chronological backtracking on plain CNF.

Solver processes used a total of 3,330.671 CPU-seconds within the allocated 3,600-core-second bound. Checkers used another 274.067 CPU-seconds. The nine Release CTest targets passed, including streaming witness classification regression cases. The budget preflight rejected 3,599 core-seconds before launching any trial. The three shards used the same recorded binary and source hashes. All measured cases appear in the aggregated report.

- [All 120 trial rows](public-benchmark-data/trials.csv)
- [Verified solve-count curves](public-benchmark-data/solved-count.svg)
- [Paired Adaptive and Kissat runtimes](public-benchmark-data/paired-runtimes.svg)

Full process logs, committed input identities and proof files are in local `results/public30-development`. Regenerate the tables and plots with `python3 tools/export_public.py --run-dir results/public30-development --output build/public30-export --plots`. The plots use Matplotlib 3.10.7. The CSV export uses only the Python standard library.
