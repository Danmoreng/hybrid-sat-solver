# Public benchmark expansion

The M12 screening run used 12 official CNFs with a five-second limit. This work package extends the same public corpus to 48 new inputs. It measures 24 development cases at 30 seconds each across five profiles and reserves a separate 24-case confirmation split. The initial comparison uses the unchanged M12 solver code, pinned dependencies and independently checked results.

## Selection

The pinned official URI list contains 400 entries. Remove the 12 M12 IDs, shuffle with Python's `random.Random(271913)` and take the first 104 entries in the shuffled order. Record the server's attachment name and compressed byte count for each. The checked-in inventory preserves this order. Keep XZ CNF archives of at most 64 MiB, taking the first entry per family. The expanded file limit during preparation is 1,536 MiB.

Family keys use the leading alphabetic stem of the attachment name after its database ID. Numeric-only stems use one group. Dimension-prefixed packings and integer-programming files have separate keys. Merge `vdwb` with `vdw`, `mexam` with `exam`, `fpsol` with `zeroin`, and `bwodo` with `bwoawm`. These keys approximate source families from archive names. They provide a conservative split for known variants. Sizes are stratified by compressed bytes below 64 KiB, 64 KiB to below 1 MiB, and at least 1 MiB. Per stratum take the first eight families absent from the M12 sample for confirmation, then the first eight remaining families for development. Verify unique source IDs and decompressed SHA-256 across both splits and the pilot.

The lock pins positions, HTTPS addresses, archive and decoded CNF hashes, and split assignments. It was generated using only URI and attachment metadata and bytes. Confirmation answers and runtimes remain unmeasured during development.

## Measurement

The profiles are adaptive, Hybrid SAT in its default mode, CaDiCaL with full witness output, Kissat, and parity-enabled CryptoMiniSat. CaDiCaL's `--modelalllits=1` addresses the partial-output issue isolated in M12. Every SAT model and UNSAT certificate is checked against the original input. Exits with missing relevant assignments carry a separate validation detail even if a different solver verifies SAT. The verifier streams ordinary formulas and normalizes the original CNF into the hybrid checker view without retaining all clauses in memory.

One worker on each of logical CPUs 3, 4 and 5 runs single-threaded solvers and checkers sequentially. These are distinct physical cores. Every profile for the same input receives the same CPU, resource limits and CNF bytes. Run order within each shard is randomized with recorded seeds. The workers share a host and CPU package, and SMT sibling exclusivity is not guaranteed. CPU assignment and per-worker environment are preserved. The solver wall cap is 30 seconds, the checker has up to 180 seconds separately, and each process has an 8 GiB address-space cap and 1 GiB per-file cap. Peak memory, CPU time, proof size and all unsolved or rejected replies remain in the raw data.

The explicit first-pass solver budget is 3,600 core-seconds for 120 trials. Validated PAR-2 adds twice the solver timeout for any unverified or unsolved trial. Compare profiles using the same limit and confirmation policy. The runner allows explicitly budgeted later 300-second development tests and confirmation tests up to 5,000 seconds. Short smoke measurements retain the original bounds.

```sh
python3 tools/bench/public_corpus.py prepare development --output build/public30/development
python3 tools/bench/public_corpus.py run development --manifest build/public30/development/public-development.json \
  --cpus 3 4 5 --timeout 30 --checker-timeout 180 --file-mib 1024 --core-seconds 3600 \
  --output results/public30-development
python3 tools/bench/report.py --run-dir results/public30-development
```

Use fresh output directories for reruns. Prepare and run `confirmation` only after freezing candidate settings and allocating the confirmation budget. Local run outputs include per-core schedules, executable commands, pinned input snapshots, trial rows, proofs, checker logs and a combined report.
