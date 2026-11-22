# M20 · Specialist scheduling and final validation

The three-way pilot uses the frozen 24 public development instances from the earlier project. The baseline remains the exact `2b88ce6` executable and published adaptive flags. The two candidates add `--progress=always` or `--progress=bounded` to those flags.

The always variant tries each successful specialist within its own size limits. The bounded variant inspects up to 1,024 clauses or 8,192 literals and counts complete signed AND gates, their variable order and repeated operand pairs. It calls complete mixed recovery when the sample supports it, and tries exact sharing when repeated pairs justify the scan. The original AND witness path still gets the first opportunity. The graph step runs on a selected XOR path using already checked equations. The 4-CNF walk is restricted to the measured lower-density range. A stalled walk stops at 60,000 work units if it has failed to halve its number of unsatisfied clauses. All attempted work shares one process, one CPU and one solver deadline. The inconclusive cube and cone-hint variants are outside this combined experiment.

Choose from the two new configurations by verified coverage first and lower suite PAR-2 second. For matched coverage and a difference under 1% in PAR-2, choose the bounded configuration. The frozen implementation remains the confirmation reference. The 60-second pilot caps solver use at 4,320 core-seconds, with 180 seconds per independent check. [Pilot lock](../../benchmarks/performance/m20-pilot.json)

Before opening the reserved files, record the chosen profile, its binary, the frozen reference and the reservation hash in a Git commit. The input preparation command verifies that freeze and locks both the compressed and decoded hashes before runs are started. The confirmation uses 24 previously unused IDs, six profiles and a 300-second solver limit. It budgets 36,000 solver core-seconds for the five main profiles plus 7,200 for the extra CryptoMiniSat profile. The separate 300-second verification allowance has its own 43,200 core-second upper bound. Both schedules limit each process to 8 GiB of memory and a 1 GiB file. Each case and all its profiles run on one pinned logical CPU, with independent shards on distinct physical cores.

The release comparison checks the 30 original CNFs on a single core with the frozen candidate, chosen candidate, Kissat, full-witness CaDiCaL and both CryptoMiniSat configurations. Eleven paired repetitions are used except on the known multi-second four-round planted query, where three are used. The separate source lanes compare AIGER against ABC in M13 and native XOR against CryptoMiniSat in M19.

The confirmation score is the sum of case PAR-2 values. A verified solver result contributes its solver seconds. A timeout or any other unverified outcome contributes 600 seconds. The acceptance criterion is an additional verified case with at least equal total coverage and better PAR-2, or a 10% reduction in PAR-2 at equal coverage. The control check also requires no loss of coverage and a PAR-2 regression of at most 5%. Report actual verification time separately.

```sh
python3 tools/bench/performance_public.py prepare-pilot \
  build/public30/development/public-development.json build/performance/m20-pilot
cmp benchmarks/performance/m20-pilot.json build/performance/m20-pilot/manifest.json
python3 tools/bench/performance_public.py run build/performance/m20-pilot/manifest.json \
  results/performance-m20-pilot --baseline build/performance/base/hybrid-sat --cpus 0 1 2 3 4 5
```
