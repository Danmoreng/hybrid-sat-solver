# M18 · Certified UNSAT after complete circuit simulation

`--cnf-cubes=covered` tries the cube pass when a fully recovered circuit with 8–17 primary inputs has exhausted its entire packed simulation without a witness. The input pin ranking favors occurrences in both signs, then total occurrences. The solver covers the four mutually exclusive assignments to two such original input variables. An independent checker regenerates each residual directly from the original CNF and checks the backend's proof. Each leaf proves the clause that excludes its cube. The complete binary split proves the original query.

Each leaf gets a nominal cap of 65,000 conflicts inside the shared solver process limit. An inconclusive leaf returns to ordinary search on the full input. Complete SAT witnesses follow the original full-model route independently of the extra switch. The prior generic cube heuristic and its 12,000-conflict budget are available through the previous decomposition option.

The fixed fixtures compare independently generated array and Wallace multiplier networks and signed DIMACS encodings of their miters. The oracle exhaustively verifies the source product or the one-pair mutation. The additional switch is required for both 17-input queries. The SAT control has exactly one possible primary assignment. The 8-, 10- and 12-input runs have eleven interleaved repetitions on CPU 4. The slow 16-/17-input refutations have three. The one-model 17-input case has eleven. All have a 30-second per-run solver cap and a separate 180-second verification cap.

[Locked inputs and profiles](../../benchmarks/performance/m18-cubes.json)

## Measurements

| Primary inputs | Frozen solver / checked total (ms) | Four cubes solver / checked total (ms) | Bundle bytes |
| --- | ---: | ---: | ---: |
| 8 | 12.016 / 147.882 | 13.945 / 368.163 | 9,920 |
| 10 | 52.144 / 217.475 | 48.176 / 431.631 | 51,027 |
| 12 | 227.963 / 514.330 | 303.884 / 904.984 | 739,528 |
| 16 | 5,980.482 / 11,114.178 | 5,478.492 / 10,201.777 | 10,844,875 |
| 17 | 6,213.021 / 11,588.839 | 5,715.236 / 10,587.031 | 10,813,828 |
| 17, one model | 6.525 / 67.513 | 8.103 / 69.304 | — |

All 200 answers were independently verified, including all 39 four-cube refutations and the eleven one-model control trials in the candidate. The candidate used all four leaves on each refutation. Its suite PAR-2 was 11.568 s versus 12.492 s frozen, with about 8–9% gains including checking on the two larger cases. Verification costs grew on the smaller cases. Coverage was equal and the 2× threshold was unmet. This remains an experimental explicit option. Release and ASan/UBSan passed all 12 tests, including rejection of a truncated branch proof. [All trial rows](m18-trials.csv) · [Paired comparisons](m18-comparisons.md)

```sh
python3 tools/bench/performance_cubes.py build/performance/m18-locked
cmp benchmarks/performance/m18-cubes.json build/performance/m18-locked/manifest.json
python3 tools/bench/performance.py run build/performance/m18-locked/manifest.json \
  results/performance-m18 --baseline build/performance/base/hybrid-sat --cpu 4
```
