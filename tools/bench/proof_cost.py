"""Estimate proof-production overhead on two certified reference queries."""
import argparse
import json
import os
from pathlib import Path
import random
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import ROOT, capture, sha256
from process import execute
from profiles import read_log, run_case
from run import artifacts as load_artifacts
from validate.model import read_status

CASES = {"affine72-unsat": "root", "guarded72-unsat": "trail"}
REPETITIONS = 4
SOLVER_LIMIT = 2


def run(args):
    if args.cpu not in os.sched_getaffinity(0):
        raise ValueError("selected CPU is outside allowed affinity")
    run_dir = args.reference.resolve()
    manifest = json.loads((run_dir / "instances.json").read_text())
    tools, _ = load_artifacts(args.candidate.resolve())
    reference = json.loads((run_dir / "run.json").read_text())
    if tools["candidate"]["sha256"] != reference["artifacts"]["candidate"]["sha256"]:
        raise ValueError("proof-cost comparison needs the measured candidate binary")
    inputs = {entry["instance_id"]: entry for entry in manifest["instances"]}
    limits = {**reference["limits"], "solver_wall_seconds": SOLVER_LIMIT, "cpu": args.cpu}
    schedule = [(case, repetition, proof) for case in CASES
                for repetition in range(1, REPETITIONS + 1) for proof in (False, True)]
    random.Random(392158).shuffle(schedule)
    output = args.output.resolve()
    output.mkdir(parents=True)
    (output / "run.json").write_text(json.dumps({
        "command": [sys.executable, *sys.argv], "commit": capture(["git", "rev-parse", "HEAD"]),
        "candidate": tools["candidate"], "reference_run": str(run_dir),
        "limits": limits, "worst_case_solver_core_seconds": len(schedule) * SOLVER_LIMIT,
    }, indent=2) + "\n")
    pairs = {}
    with (output / "runs.jsonl").open("x", buffering=1) as raw:
        for ordinal, (case, repeat, enable) in enumerate(schedule, 1):
            entry = inputs[case]
            formula = run_dir / entry["path"]
            if sha256(formula) != entry["sha256"]:
                raise ValueError(f"reference input changed: {case}")
            folder = output / "cases" / f"{ordinal:04}"
            profile = f"xor-{CASES[case]}"
            if enable:
                record = run_case(profile, tools, formula, folder, limits, expected="UNSAT")
                valid = record["event"] == "SOLVED"
            else:
                folder.mkdir(parents=True)
                argv = [tools["candidate"]["path"], f"--xor={CASES[case]}", "--proof-format=xor", formula]
                proc = execute(argv, folder, "solver", SOLVER_LIMIT, limits["memory_bytes"], args.cpu)
                valid = (not proc["timed_out"] and proc["exit_code"] == 20
                         and read_status(read_log(folder, proc["stdout"]).splitlines()) == "UNSAT")
                record = {"process": proc, "status": "UNSAT" if valid else "UNKNOWN",
                          "validation": {"status": "UNVERIFIED", "detail": "PROOF_DISABLED"}}
            record.update(instance=case, repetition=repeat, proof_enabled=enable,
                          input_sha256=entry["sha256"], log_directory=str(folder.relative_to(output)))
            raw.write(json.dumps(record) + "\n")
            if not valid:
                raise RuntimeError(f"proof-cost trial failed: {case}, repetition {repeat}, proof={enable}")
            pairs.setdefault((case, repeat), {})[enable] = record

    print("| Instance | No proof ms | Proof ms | Paired overhead ms | Checker ms | Proof bytes |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    for case in CASES:
        values = [pair for (instance, _), pair in pairs.items() if instance == case]
        inactive = [1000 * pair[False]["process"]["wall_seconds"] for pair in values]
        active = [1000 * pair[True]["process"]["wall_seconds"] for pair in values]
        validation = [1000 * pair[True]["validation"]["process"]["wall_seconds"] for pair in values]
        cost = median(right - left for left, right in zip(inactive, active))
        proof_bytes = int(median(pair[True]["proof"]["bytes"] for pair in values))
        print(f"| {case} | {median(inactive):.3f} | {median(active):.3f} | {cost:.3f} | "
              f"{median(validation):.3f} | {proof_bytes} |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    parser.add_argument("--cpu", type=int, required=True)
    try:
        run(parser.parse_args())
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        parser.exit(2, f"{error}\n")
