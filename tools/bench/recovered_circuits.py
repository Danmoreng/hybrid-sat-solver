"""Compare recovered CNF gates and packed search widths on plain DIMACS files."""
import argparse
import json
from pathlib import Path
import random
import subprocess
import sys

from run import ROOT, artifacts, environment, run_case, sha256
from circuit_run import flags
from generate import encode

sys.path.insert(0, str(ROOT / "tools/validate"))
from holdout_circuits import reduced_hash
from model import read_formula


def permuted(source, target, seed):
    variables, rows = read_formula(source)
    rng = random.Random(seed)
    renamed = [0, *rng.sample(range(1, variables + 1), variables)]
    for i in range(1, variables + 1):
        if rng.getrandbits(1):
            renamed[i] *= -1
    clauses = []
    for _, row in rows:
        clause = [renamed[abs(lit)] if lit > 0 else -renamed[-lit] for lit in row]
        rng.shuffle(clause)
        clauses.append(clause)
    rng.shuffle(clauses)
    target.write_text(encode(variables, clauses))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--original", type=Path, required=True)
    cli.add_argument("--cpu", type=int, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    binary = ROOT / "build/release/hybrid-sat"
    tools, _ = artifacts(binary)
    cases = {"original": args.original.resolve(), "renamed": out / "renamed.cnf"}
    permuted(cases["original"], cases["renamed"], 44281)
    for rounds, bits, seed in ((3, 15, 44293), (4, 17, 44351)):
        name = f"fresh-{rounds}r-{seed}"
        case = out / name
        case.mkdir()
        query, _ = reduced_hash(case, rounds, bits, seed, True)
        cases[name] = case / "query.cnf"
        subprocess.run([binary, "--aiger", "--compile-only", "--emit-cnf", cases[name],
                        *flags(query, case), case / "left.aag"], check=True)
    profiles = ("cnf-circuit-word", "cnf-circuit-wide", "kissat")
    limits = dict(cpu=args.cpu, memory_bytes=8*1024**3, solver_wall_seconds=30, checker_wall_seconds=180)
    schedule = [(case, profile, repeat) for case in cases for profile in profiles for repeat in range(1, 4)]
    random.Random(44357).shuffle(schedule)
    (out / "schedule.json").write_text(json.dumps(dict(inputs={k: sha256(v) for k,v in cases.items()},
                                                      artifacts=tools, environment=environment(args.cpu),
                                                      limits=limits, order=schedule), indent=2))
    failures = 0
    with (out / "trials.jsonl").open("x", buffering=1) as trials:
        for case, profile, repeat in schedule:
            folder = out / "runs" / case / profile / str(repeat)
            result = run_case(profile, tools, cases[case], folder, limits, expected="SAT")
            failures += result["event"] not in ("SOLVED", "TIMEOUT")
            trials.write(json.dumps(dict(case=case, tag=profile, repetition=repeat, **result)) + "\n")
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
