"""Generate a DIMACS-heavy development fixture and compare certified parser builds."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import random
import shutil
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import ROOT, capture, sha256
from profiles import run_case
from run import artifacts, environment

CASES = {"parse-heavy": "UNSAT", "policy-pigeonhole": "UNSAT",
         "policy-guarded-unsat": "UNSAT", "policy-planted": "SAT"}


def prepare(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(110394)
    with path.open("w", encoding="ascii") as target:
        print("p cnf 20000 360000", file=target)
        print("1 0\n-1 0", file=target)
        for _ in range(359998):
            a, b, c = (rng.randrange(2, 20001) for _ in range(3))
            print(a, -b, c, 0, file=target)


def compare(args):
    if args.repetitions <= 0 or args.cpu not in os.sched_getaffinity(0):
        raise ValueError("use positive repetitions and an available CPU")
    tools, deps = artifacts(args.candidate.resolve())
    variants = {"before": args.before, "release": args.candidate, "lto": args.lto, "pgo": args.pgo}
    output = args.output.resolve()
    output.mkdir(parents=True)
    builds = {}
    for label, file in variants.items():
        file = file.resolve(strict=True)
        commands = file.with_name("compile_commands.json").resolve(strict=True)
        saved = output / f"{label}-compile.json"
        shutil.copyfile(commands, saved)
        builds[label] = {"path": str(file), "sha256": sha256(file), "compile_commands_sha256": sha256(saved)}
    (output / "inputs").mkdir()
    for name in CASES:
        target = output / "inputs" / f"{name}.cnf"
        if name == "parse-heavy":
            prepare(target)
        else:
            shutil.copyfile(args.fixtures / target.name, target)
    inputs = {file.stem: sha256(file) for file in sorted((output / "inputs").glob("*.cnf"))}
    limits = {"solver_wall_seconds": 2, "checker_wall_seconds": 60, "memory_bytes": 8 * 1024**3,
              "cpu": args.cpu}
    order = [(rep, name, label) for rep in range(args.repetitions) for name in CASES for label in builds]
    random.Random(110361).shuffle(order)
    (output / "run.json").write_text(json.dumps({
        "argv": [sys.executable, *sys.argv], "source": capture(["git", "rev-parse", "HEAD"]),
        "order_seed": 110361, "inputs": inputs, "builds": builds, "dependencies": deps,
        "profile": "policy-adaptive", "environment": environment(args.cpu), "limits": limits,
        "runner_sha256": sha256(Path(__file__)), "repetitions": args.repetitions,
    }, indent=2) + "\n")
    results = defaultdict(list)
    (output / "cases").mkdir()
    with (output / "runs.jsonl").open("x", buffering=1) as raw:
        for idx, (repeat, name, label) in enumerate(order):
            row = run_case("policy-adaptive", {**tools, "candidate": builds[label]},
                           output / "inputs" / f"{name}.cnf", output / "cases" / f"{idx:04d}",
                           limits, expected=CASES[name])
            row.update(repetition=repeat, instance=name, build=label, case=f"cases/{idx:04d}",
                       input_sha256=inputs[name])
            raw.write(json.dumps(row) + "\n")
            results[name, label].append(row)
    report = ["| Case | Build | Verified | Median wall ms | Median parse ms | Median solve/proof ms |",
              "| --- | --- | ---: | ---: | ---: | ---: |"]
    for name in CASES:
        for label in builds:
            rows = results[name, label]
            verified = [r for r in rows if r["event"] == "SOLVED"]
            def millis(timings):
                return f"{1000 * median(timings):.3f}" if timings else "—"
            phase = lambda key: millis([r["phase_seconds"][key] for r in verified])
            wall = millis([r["process"]["wall_seconds"] for r in verified])
            report.append(f"| {name} | {label} | {len(verified)}/{len(rows)} | {wall} | "
                          f"{phase('parse')} | {phase('solve_and_proof_close')} |")
    (output / "report.md").write_text("\n".join(report) + "\n")
    return int(any(row["event"] != "SOLVED" for rows in results.values() for row in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", type=Path)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    parser.add_argument("--lto", type=Path)
    parser.add_argument("--pgo", type=Path)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "build/benchmarks")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--repetitions", type=int, default=5)
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare)
        return 0
    if not all((args.before, args.lto, args.pgo, args.output)):
        parser.error("comparison requires --before, --lto, --pgo and --output")
    return compare(args)


if __name__ == "__main__":
    sys.exit(main())
