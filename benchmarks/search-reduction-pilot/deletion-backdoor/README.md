# Bounded deletion backdoors into Horn-SAT and 2-SAT

The opt-in `--decompose=deletion-backdoor` normalizes a scoped plain CNF and finds a set of at most six variables. Each Horn obstruction offers two positive variables. Each 2-CNF obstruction offers three distinct variables. Searching a given maximum width (k) uses at most (O(2^k)) or (O(3^k)) nodes respectively, each with a clause scan. The pilot jointly caps both searches at 2,000 nodes and 750,000 occurrence-work units.

Every restriction of the chosen variables belongs to the selected class. The existing linear-time Horn or SCC solver decides each actual restriction. SAT returns a lifted model checked against the complete original formula. The bound for a supplied cut is (2^k O(n + L)), where (L) is the encoded literal-and-row count and (n) is the declared variable count. The independent verifier checks the class condition and decides every restriction itself for UNSAT. Its versioned source-bound certificate includes the user scope and cut, and directly supports width zero. Missing structure, unsupported inputs, or exhausted discovery take the ordinary complete route.

All 120 trials verified across four arms. The solver and checker used identical limits within the study, including 1 MiB per output file. The UNSAT proof size ranged from 114 to 137 bytes on the targeted examples. [Limits and seeds](design.json) · [Certified trial CSV](trials.csv) · [Freeze](freeze.json) · [Summary](summary.json)

| Target | Certified leaves | Flat → backdoor checked median |
| --- | ---: | ---: |
| Horn, width 0 | 1 | 72.2 → 40.9 ms |
| Horn, width 2 | 4 | 71.4 → 41.5 ms |
| 2-SAT, width 2 | 4 | 71.2 → 41.8 ms |
| Smaller Horn, width 6 | 64 | 71.2 → 52.7 ms |
| Larger Horn, width 6 | 64 | 71.9 → 90.8 ms |
| No-small-backdoor control | Complete fallback | 30.6 → 31.7 ms |

The early and late SAT fixtures used one and sixteen leaves respectively. The larger width-six case spent its saving on independently reading and evaluating all restrictions. The results support the scoped opt-in and conservative general routing. Release and host ASan/UBSan/LeakSanitizer passed all 14 targets. Exhaustive small tests compare both independent class deciders with truth tables. Mutated cuts and assumption scopes are rejected.

```sh
python3 tools/bench/abstraction_session.py \
  benchmarks/search-reduction-pilot/deletion-backdoor/design.json /tmp/deletion-backdoor-pilot \
  --candidate build/release/hybrid-sat --prior /path/to/c7aab87-release
```
