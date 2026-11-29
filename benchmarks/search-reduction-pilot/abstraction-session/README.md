# Monotone CaDiCaL sessions for abstraction refinement

The opt-in `--decompose=abstraction-incremental` uses a stable plain-CNF variable universe. Each relaxation adds only the newly selected original clauses. The solver reapplies the user's assumptions for each query through CaDiCaL's temporary assumption API. The session reports cumulative-counter deltas and separates backend constructions from queries. If the experiment reaches its refinement boundary or its query is inconclusive, the original complete path is available.

When proof is requested, a session contradiction is replayed on the selected original source rows using the existing scoped component certificate. The independent verifier checks the assumption scope and the source mapping. A bounded replay that cannot establish the contradiction falls back to the complete query. The current proof path therefore counts each exploratory query and each certified replay as distinct work.

The study froze 13 inputs and ran four variants in five rotated cold-process repeats on logical CPU 5. The published pilot snapshot and the candidate's certified cold path serve as regression controls. The rebuild arm uses the same stable variable IDs, assumptions, clause insertion order and deferred proof workflow as the persistent arm. It constructs a new CaDiCaL instance per refinement query. All 260 trial results were independently verified. [Design and limits](design.json) · [Frozen inputs](cases.json) · [Executable and host lock](freeze.json) · [Per-trial CSV](trials.csv) · [Summary](summary.json)

| Case | Persistent checked median | Same-route rebuild median | Persistent / rebuild constructions |
| --- | ---: | ---: | ---: |
| Two-round SAT, 5,500 variables | 57.4 ms | 57.5 ms | 1 / 2 |
| Two-round UNSAT, 5,500 variables | 100.0 ms | 99.4 ms | 2 / 3 |
| Refinement-cap fallback | 46.3 ms | 46.2 ms | 2 / 5 |
| Retained base, 180 variables | 37.4 ms | 38.3 ms | 1 / 4 |
| Retained base, 256 variables | 42.0 ms | 50.8 ms | 1 / 5 |
| Retained base, 360 variables | 80.8 ms | 62.9 ms | 1 / 5 |

The 256-variable case saved 3,020 clause loads and took 478 conflicts in exploratory queries, compared with 1,660 with rebuilds. The 360-variable case also saved clause loads but took 4,329 exploratory conflicts versus 2,185. The retained-base family failed the required 20% reduction in checked time. Both session modes remain opt-in. [Measured work and checked times](trials.csv)

For a supplied monotone sequence of selected subsets, warm loading is linear in the literal occurrences of their union. Rebuilding loads the occurrences of every subset separately. CDCL search and verification retain their own costs. The measured SAT results do not imply a general time bound.

The Release and host ASan/UBSan/LeakSanitizer suites each passed 14 of 14 targets. The tests cover opposing successive assumptions, failed assumptions, resumption after UNKNOWN, adding clauses over prior model variables, and rejection of an UNSAT certificate when replayed in a different user scope.

```sh
python3 tools/bench/abstraction_session.py \
  benchmarks/search-reduction-pilot/abstraction-session/design.json /tmp/abstraction-session-pilot \
  --candidate build/release/hybrid-sat --prior /path/to/e84d8cd-release
```
