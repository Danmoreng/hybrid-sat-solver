# Persistent assumption queries across four cubes

The opt-in `--decompose=cubes-incremental` retains one plain-CNF session while querying the existing four leaves. Each query reapplies the user scope and adds only the two temporary leaf assumptions. The same-route `cubes-rebuild` control reconstructs that session for each leaf. The decisive SAT model is checked against the temporary assumptions and the original formula.

For an UNSAT proof, each of the four leaves is replayed on the certified cold residual route. The existing branch bundle binds each proof to its separate Boolean assignment and the full user scope. The independent verifier rejects wrong scopes and substituted branch proofs. Discovery and proof replay charge actual backend conflicts against the same allowance, with a reserve for the complete fallback when the caller requests a conflict cap. The external wall, memory and proof limits apply to the whole process. A proof-free fallback may continue from the remembered state after clearing leaf assumptions.

Each arm verified 40 of 50 trials at equal solver and checker limits. The two 70-vertex UNSAT families hit the 2 s solver limit in all four arms. The 42-vertex UNSAT case took **285.0 ms** with the persistent session, **249.5 ms** with rebuilds on the same route, and **230.2 ms** on the certified cold path. SAT controls were roughly unchanged. There was insufficient checked-time evidence for promotion. Assumption-state reuse is retained as an opt-in mechanism for the later adaptive experiment. [Trial data](trials.csv) · [Frozen inputs](cases.json) · [Limits and profiles](design.json) · [Executable lock](freeze.json) · [Coverage and checked scores](summary.json)

Release and host ASan/UBSan/LeakSanitizer passed all 14 test targets. The four-leaf integration test verifies an actual branch proof and its scope. The separate session test alternates contradictory temporary scopes and resumes after a limited query.

```sh
python3 tools/bench/abstraction_session.py \
  benchmarks/search-reduction-pilot/cube-session/design.json /tmp/cube-session-pilot \
  --candidate build/release/hybrid-sat --prior /path/to/3d325bd-release
```
