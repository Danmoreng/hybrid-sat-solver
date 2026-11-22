# Benchmark results

Each local run contains the instance and source snapshots, resolved commands, environment and build metadata, a JSONL record per trial, raw solver and checker logs, and certificates. Run directories are ignored by Git.

`python3 tools/bench/report.py --run-dir <directory>` produces a Markdown report from a complete run. It reports confirmed SAT and UNSAT counts, failures, solver and validation timing, proof size, peak memory and validated PAR-2 per repetition.
