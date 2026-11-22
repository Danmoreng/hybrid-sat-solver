# M20 · Public 60-second pilot

All 72 scheduled outcomes were recorded. Each profile verified two SAT models and one UNSAT proof on the same three development cases. The other 21 trials per profile reached the solver limit. Actual solver CPU use was 3,907.9 seconds against the 4,320-second ceiling.

| Profile | Verified | Suite PAR-2 (s) |
| --- | ---: | ---: |
| Frozen hybrid | 3/24 | 2,559.958 |
| Always schedule | 3/24 | 2,555.766 |
| Bounded schedule | 3/24 | 2,568.733 |

The two new variants differ by 0.51% in suite PAR-2 with the same verified coverage. The predeclared tie rule selects the bounded schedule. It solved `divs` at 9.62 s versus 10.85 s frozen. The `ntil` case took 31.02 s bounded, 18.63 s always and 21.31 s frozen. The data supports carrying the bounded experiment forward under the tie rule. The 300-second confirmation is responsible for the release decision.

The [release freeze](../../benchmarks/performance/m20-release-freeze.json) records the source, binary, input reservation, external artifacts and scoring rule before opening any of the reserved files. [Protocol](m20-protocol.md) · [Pilot rows](m20-pilot-trials.csv) · [Per-case comparison](m20-pilot-comparisons.md)
