# Frozen public confirmation

Use all 24 reserved instances in the family-separated confirmation split from `benchmarks/public2026.json`. The earlier 24-instance development split and the original 12-instance screening are separate measurements. Acquire and verify the frozen input bytes before launching any confirmation solver.

Keep the five profiles from the 30-second public development baseline and add the combined structured profile. Its flags are `--policy=adaptive-pivot --proof-format=auto-binary --xor-split=root --cdcl-chrono=backend --local-search=adaptive`. The profile combines the independently measured plain DRAT route, maintained parity, bounded root split, binary proof encoding and small 3-CNF walk gate. Other narrow experimental settings retain their explicit flags.

Run one repetition on the complete split with 45 seconds per solver, 8 GiB per process and a 1 GiB output-file cap. Compare identical source CNFs and one solver core at a time. Parallelize independent cases on CPUs 3, 4 and 5 on distinct physical cores. The same CPU runs all profiles of one case. The complete schedule has 144 solver trials and a ceiling of 6,480 solver core-seconds. Give each independent verifier 180 seconds. Preserve complete SAT models and all available UNSAT proofs.

Count only independently verified SAT and UNSAT. Record wall time to answer, checker time, proof size, CPU work and all outcome classes. Use PAR-2 with a 90-second penalty for every unverified trial. Report one repetition per profile and the observed instance-family diversity. Keep this split reserved for a frozen test and base any further tuning on development data.

```sh
cmake --build --preset release
python3 tools/bench/public_corpus.py prepare confirmation --output build/public30/confirmation
python3 tools/bench/public_corpus.py run confirmation --config public-structured \
  --manifest build/public30/confirmation/public-confirmation.json \
  --cpus 3 4 5 --timeout 45 --checker-timeout 180 --file-mib 1024 \
  --core-seconds 6480 --output results/public45-confirmation
```
