# SAT Solver Codex Starter Package

Use this package to start implementing the hybrid SAT solver described in SAT_SOLVER_DEVELOPMENT_PLAN.md.

The package contains a researched development specification, prompts, and benchmark configuration templates. It contains no solver implementation, benchmark downloads, or measured results.

## First session

1. Put this folder in the local project directory you want Codex to work on.
2. Give Codex prompts/START_HERE.txt and the development plan.
3. Have Codex complete M0 and M1 before enabling a new algebraic module.
4. Review the measured baseline and correctness results, then proceed with one circuit or XOR experiment.

## Files

- SAT_SOLVER_DEVELOPMENT_PLAN.md contains the complete roadmap, mathematical approaches, 13 milestones, benchmark policy, and 38 primary-source references.
- prompts/START_HERE.txt is the initial implementation prompt.
- prompts/NEXT_EXPERIMENT.txt is the prompt for a later milestone or ablation.
- benchmarks/baseline_candidates.json lists researched release candidates to resolve into a real dependency lockfile.
- benchmarks/suites.template.json specifies proposed benchmark tiers and a 30-case analogue family allocation.
- benchmarks/tweet_reproduction.template.json records what exact reproduction still needs.

The benchmark files are valid JSON specifications. They are not runnable experiment manifests until Codex has created instances, filled paths and hashes, and implemented the runner.

Keep exact tweet reproduction separate from analogous experiments. Retain unknown metadata as null. Validate original SAT assignments and complete UNSAT proof chains before counting certified results.
