# M20 · Public 300-second confirmation

The bounded configuration was selected on the 60-second development pilot and committed in `6096494` before opening any confirmation input. The locked executable SHA-256 is `e2cfbc1d4b2e2a81a950196f44bc9dc9c1e771e900285396ed4ec4e234dfc0d6`. The test uses 24 previously unused public SAT Competition IDs with unique input bytes and compares the two hybrid configurations to Kissat 4.0.4, full-witness CaDiCaL 3.1.0 and CryptoMiniSat 5.18.0 in its default and documented parity configurations. [Release freeze](../../benchmarks/performance/m20-release-freeze.json) · [Locked input catalog and hashes](../../benchmarks/performance/m20-confirmation.json) · [Pilot](m20-pilot.md)

Each of the 144 trials gets 300 seconds for solving and a separate 300-second allowance for independent verification. File size is capped at 1 GiB and process memory at 8 GiB. Each input's six profiles run on the same pinned core. The original five profiles share a budget of 36,000 solver core-seconds. The parity profile adds 7,200 solver core-seconds, and verification has a separate allowance of 43,200 checker core-seconds. Across six physical cores, shards whose cores were still producing the final structured source comparisons began after those comparisons finished. Solver PAR-2 charges 600 seconds for each unverified outcome.

The selected hybrid flags are `--policy=adaptive-pivot --proof-format=auto-binary --xor-split=root --cdcl-chrono=backend --local-search=adaptive --progress=bounded`. The frozen comparison uses the published settings of the original reference with the same proof and independent checking discipline.

## Verified coverage and cost

All 144 scheduled trials were recorded. Independent checks accepted 51 answers across 12 distinct inputs, with agreement on the status wherever two or more profiles verified an answer. There were 77 solver timeouts, 15 proof-file limit exits, and one checker timeout. The table reports CPU time consumed by all trials, including work on unsuccessful runs. The checked rate divides verified answers by the combined solver and checker CPU hours.

| Profile | SAT | UNSAT | Solver timeouts | Proof-file limits | Checker timeouts | Suite PAR-2 (s) | Solver CPU (s) | Checker CPU (s) | Verified / checked core-hour |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hybrid bounded | 4 | 3 | 16 | 1 | 0 | 10,642.126 | 5,528.740 | 73.737 | 4.50 |
| Hybrid frozen | 4 | 3 | 15 | 2 | 0 | 10,658.081 | 5,505.851 | 85.323 | 4.51 |
| Kissat 4.0.4 | 6 | 3 | 11 | 3 | 1 | 9,481.400 | 4,581.976 | 383.095 | 6.53 |
| CaDiCaL 3.1.0, full model | 4 | 3 | 16 | 1 | 0 | 10,649.990 | 5,534.194 | 79.107 | 4.49 |
| CryptoMiniSat 5.18.0, default | 6 | 4 | 11 | 3 | 0 | 9,130.014 | 4,538.680 | 21.922 | 7.89 |
| CryptoMiniSat 5.18.0, parity | 7 | 4 | 8 | 5 | 0 | 8,803.371 | 4,353.500 | 27.235 | 9.04 |

The two hybrid profiles verified the same seven inputs. The bounded candidate reduced suite PAR-2 by 0.15%, below the 10% target at equal coverage. The largest absolute saving was on the factorization instance (`public-312`), where solver time fell from 64.92 to 47.90 seconds and checked wall time fell from 108.29 to 78.35 seconds. The default CryptoMiniSat profile verified this input in 38.48 seconds including checking. The CryptoMiniSat parity profile led the suite by both verified coverage and PAR-2. The result covers this 24-input sample and these limits.

The proof-file exits all reached 1 GiB, including all six profiles on `public-030`. On `public-381`, Kissat returned UNSAT after 145.72 seconds and the checker reached its 300-second cap, so the trial scored 600 seconds. [Trial rows with solver and checker costs](m20-confirmation-trials.csv) · [Matched wall-clock totals and factors against Kissat and the fastest verified external profile](m20-confirmation-comparisons.md)

## Outcomes by family

`T` denotes a solver timeout, `F` a proof-file limit, and `C` a checker timeout. SAT and UNSAT denote independently verified answers.

| Family | Input | Bounded | Frozen | Kissat | CaDiCaL | CMS default | CMS parity |
| --- | --- | --- | --- | --- | --- | --- | --- |
| vdw | public-009 | T | T | T | T | T | T |
| toughsat | public-012 | SAT | SAT | SAT | SAT | T | SAT |
| hantzsche | public-029 | T | T | T | T | SAT | SAT |
| exam | public-030 | F | F | F | F | F | F |
| zeroin | public-039 | T | T | T | T | T | F |
| sdp | public-046 | SAT | SAT | T | SAT | SAT | SAT |
| xorshift | public-057 | T | F | T | T | F | F |
| rectpack | public-060 | T | T | T | T | T | T |
| ais | public-061 | UNSAT | UNSAT | UNSAT | UNSAT | UNSAT | UNSAT |
| lightsout | public-066 | T | T | SAT | T | SAT | SAT |
| inverse | public-067 | T | T | T | T | T | T |
| ntil | public-072 | SAT | SAT | SAT | SAT | SAT | SAT |
| lattice | public-082 | T | T | F | T | T | F |
| mdp | public-112 | T | T | T | T | UNSAT | UNSAT |
| puzzle | public-139 | T | T | SAT | T | T | T |
| shuffling | public-140 | T | T | F | T | T | T |
| sbdp | public-148 | T | T | T | T | T | F |
| numeric | public-174 | T | T | T | T | F | T |
| mp1 | public-218 | T | T | SAT | T | SAT | SAT |
| scpc | public-240 | UNSAT | UNSAT | UNSAT | UNSAT | UNSAT | UNSAT |
| channel | public-279 | T | T | T | T | T | T |
| schooltt | public-311 | SAT | SAT | SAT | SAT | SAT | SAT |
| factorize | public-312 | UNSAT | UNSAT | UNSAT | UNSAT | UNSAT | UNSAT |
| graph-coloring | public-381 | T | T | C | T | T | T |

## Release decision

Keep the existing selection policy as the default and expose the bounded policy through `--progress=bounded`. The public score missed its adoption threshold. The bounded profile exceeded the 5% structured control-suite limit twice with the same verified coverage as the frozen profile. Solver PAR-2 rose by 5.36% in the full comparison and 6.90% in the independently shuffled repeat. All 12 tests passed in the Release and sanitizer builds. [Structured regression and source validation](m20-release-validation.md)

## Reproduction

```sh
python3 tools/bench/performance_public.py prepare-confirmation \
  benchmarks/performance/m20-release-freeze.json build/performance/m20-confirmation
cmp benchmarks/performance/m20-confirmation.json build/performance/m20-confirmation/manifest.json
python3 tools/bench/performance_public.py run build/performance/m20-confirmation/manifest.json \
  results/performance-m20-confirmation --baseline build/performance/base/hybrid-sat --cpus 0 1 2 3 4 5
```

The runner retains `schedule.json`, `run.json`, `runs.jsonl`, and per-trial solver, checker and proof artifacts in the results directory. The recorded manifest SHA-256 is `50a86d91cb516004d025fc15caf064a2fbfc156da9c2b6dc2e5e93704ec3d291`. The combined raw trial log SHA-256 is `e29bece83b618d7cb3fb82d4ad221e71e2e051eb7fddda17540a5f315e57799f`. The runner exits with status 1 on this complete run because it recorded file-limit and checker failures. The trial checks verified every scheduled case/profile pair, CPU matching, frozen input and executable hashes, and the scoring of all stopped or unverified trials.
