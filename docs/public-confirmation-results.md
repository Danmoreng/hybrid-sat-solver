# Held-out public confirmation results

All 144 scheduled trials ran on the 24 reserved SAT Competition inputs with the frozen six-profile schedule. Source hashes, one CPU per matched case, tool hashes and a clean checkout at `d5bcbf26b260858a3bdedfd7bcafc3facb98c69f` were verified across all three shards. The measured candidate binary was `984b7bfdeed3d85402191b732e6b381eddf9e945be3cbe047203506350bd75b6`. [Protocol and reproduction command](public-confirmation-protocol.md)

| Profile | Verified SAT | Verified UNSAT | Solver timeouts | Other outcomes | PAR-2 sum (s) |
| --- | ---: | ---: | ---: | --- | ---: |
| Prior adaptive policy | 2 | 0 | 22 | — | 2,008.152 |
| Structured adaptive candidate | 2 | 0 | 22 | — | 2,018.683 |
| Hybrid SAT default | 2 | 0 | 22 | — | 2,017.883 |
| CaDiCaL with complete witness output | 2 | 0 | 22 | — | 2,017.967 |
| Kissat | 3 | 1 | 19 | 1 checker timeout | 1,843.296 |
| CryptoMiniSat parity | 3 | 0 | 20 | 1 file limit | 1,921.782 |

The verifier confirmed 15 results across seven distinct cases. There were 127 solver timeouts. CryptoMiniSat reached the one-GiB file cap on the `xorshift` instance. Kissat returned UNSAT on `linked`, where DRAT-trim exhausted the separate 180-second allowance. Both runs incurred the same 90-second scoring penalty as a solver timeout. Independent verification produced no rejection among completed checks.

The structured candidate and the prior adaptive policy solved the same two instances. On `medium`, the structured candidate took 3.226 s and the prior adaptive policy 4.459 s. On `ws`, they took 35.457 and 23.693 s. Both structured answers used the plain DRAT route with the ordinary walk schedule. Across the schedule the structured policy selected plain DRAT 17 times and binary XLRUP seven times, counting timed-out runs with a selected format. Kissat led the comparison by verified coverage and PAR-2. CryptoMiniSat was fastest on `sdp` and supplied two other verified SAT answers. Public coverage remained at two verified answers for each candidate profile.

The three shards used 5,991.389 solver CPU-seconds against the 6,480-core-second ceiling and another 280.373 CPU-seconds for verification. Each profile ran once per case. The matched comparison uses identical original CNFs, a 45-second solver cap, 8 GiB per process and the full verifier budget. Solver time includes proof production. Checker time is reported separately.

- [All 144 trial rows](public-confirmation-data/trials.csv)
- [Tool, source, host and manifest identities](public-confirmation-data/provenance.json)
- [Verified solve-count curves](public-confirmation-data/solved-count.svg)
- [Paired structured-candidate and Kissat timings](public-confirmation-data/paired-runtimes.svg)

Full model and proof artifacts, original files and individual process logs are in local `results/public45-confirmation`. The runner aggregated all 48 trials from each shard. Its overall exit code reflects the recorded file and verification limits. Release and ASan/UBSan passed all 12 test targets.

```sh
python3 tools/export_public.py --run-dir results/public45-confirmation \
  --output docs/public-confirmation-data --plots --metadata
```
