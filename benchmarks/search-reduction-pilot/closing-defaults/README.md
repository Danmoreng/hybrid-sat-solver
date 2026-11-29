# Published-default regression controls

The final solver implementation at `a696fa4` was paired with the published `8a07d89` executable. Neither arm enabled a new solver profile. Both used timing diagnostics and the same automatic binary proof selection. Twelve generated controls cover planted CNF, pigeonhole, plain and native affine systems, a ripple adder, a backdoor and a branch tree. Five rotated repetitions per arm yielded 120 independently verified answers, including 60 SAT models and 60 UNSAT proofs. Both arms verified every case.

The checked score across the 12 cases is the sum of the per-case medians. The published build scored 489.72 ms and the current build 487.60 ms. The largest per-case increase was 1.34%. The data cover a small regression screen. They provide no new SAT Competition or SHA speedup claim.

The pinned solver screen used five of the same plain-CNF problems and three native CNF-XOR problems. All 111 trials verified. The plain-CNF arms included the wrapper, CaDiCaL, Kissat and both CryptoMiniSat configurations. The native arms included three existing wrapper modes and native CryptoMiniSat. Results are independently checked under a 2-second solve limit, 60-second checker limit and 1 MiB maximum output file size.

## Fresh SHA circuit controls

Two fresh full-round problems use separate generated messages, digest targets, and free positions. Two reduced-round problems use separate seeded messages and target output bits. Each arm used the same input and mode on the same CPU, and SAT verification includes evaluating the original AIG plus recomputing the corresponding hash or reduced compression state. Full and reduced rounds are reported separately.

| Regime | Profile | Published verified | Current verified | Checked medians, published / current |
|---|---|---:|---:|---:|
| 3 rounds, 8 unknown bits | Existing legacy packed profile | 3/3 | 3/3 | 49.23 / 48.89 ms |
| 4 rounds, 12 unknown bits | Existing legacy packed profile | 3/3 | 3/3 | 54.75 / 54.93 ms |
| 64 rounds, 8 unknown bits | Existing larger AVX2 profile | 3/3 | 3/3 | 441.55 / 415.46 ms |
| 64 rounds, 12 unknown bits | Existing larger AVX2 profile | 3/3 | 3/3 | 415.16 / 417.63 ms |

Both binaries also attempted the two full-round cases under the legacy profile. Its packed node cap sent the queries to CDCL, and all 12 attempts reached the two-second solver limit without a result. Those attempts are retained in the legacy trials. The existing larger profile used the same time allowance and solved all 12 full-round runs. The timings are regression controls, with no change to the full-round SHA search space. [Legacy cases and trials](sha/legacy/cases.json) · [Legacy raw scores](sha/legacy/trials.csv) · [Larger cases and trials](sha/larger/cases.json) · [Larger raw scores](sha/larger/trials.csv)

[Default comparison design](design.json) · [Frozen cases](cases.json) · [Executable and resource lock](freeze.json) · [Default comparison trials](trials.csv) · [Pinned solvers and proof policies](comparators/freeze.json) · [Pinned solver trials](comparators/trials.csv)
