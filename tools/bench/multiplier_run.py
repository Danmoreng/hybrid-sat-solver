"""Compare bounded polynomial multiplier verification with certified SAT miters."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import ROOT, sha256
sys.path.insert(0, str(ROOT / "tools/validate"))
from circuit_run import CHECKER_LIMIT, MEMORY, SOLVER_LIMIT, run_case
from holdout_circuits import Bits, multiplication
from multiplier import read_multiplier, verify_all
from process import execute
from profiles import read_log
from run import artifacts, environment, source_identity

POLYNOMIAL = ROOT / "tools/multiplier_polynomial.py"
CHECKER = ROOT / "tools/validate/multiplier.py"
PROFILES = ("polynomial", "sat")
FIXTURES = (
    (3, "ripple", ""), (4, "carry-save", ""), (5, "ripple", ""),
    (6, "carry-save", ""), (7, "ripple", ""), (8, "carry-save", ""),
    (5, "ripple", "flipped"), (8, "carry-save", "rare"),
)


def carry_save(net, a, b):
    columns = [[] for _ in range(2 * len(a))]
    for i, left in enumerate(a):
        for j, right in enumerate(b):
            columns[i + j].append(net.conjunction(left, right))
    for i, column in enumerate(columns):
        while len(column) > 2:
            x, y, z = (column.pop() for _ in range(3))
            pair = net.xor(x, y)
            column.append(net.xor(pair, z))
            carry = net.disjunction(net.conjunction(x, y), net.conjunction(pair, z))
            if i + 1 < len(columns):
                columns[i + 1].append(carry)
    left, right = zip(*(column + [0] * (2 - len(column)) for column in columns))
    return net.add(left, right)


def fixture(folder, width, architecture, mutation):
    folder.mkdir()
    a = [2 * (i + 1) for i in range(width)]
    b = [2 * (i + width + 1) for i in range(width)]
    for name, method in (("left", architecture), ("right", "carry-save" if architecture == "ripple" else "ripple")):
        net = Bits(2 * width)
        outputs = (multiplication(net, b, a, reverse=True) if method == "ripple"
                   else carry_save(net, a, b))
        if name == "left" and mutation == "flipped":
            outputs[width] ^= 1
        if name == "left" and mutation == "rare":
            enabled = 1
            for wire in a + b:
                enabled = net.conjunction(enabled, wire)
            outputs[-1] = net.xor(outputs[-1], enabled)
        net.write(folder / f"{name}.aag", outputs)
    reference = folder / "right.aag"
    if not verify_all(read_multiplier(reference, width), width):
        raise ValueError("SAT reference does not implement integer multiplication")


def run_polynomial(source, width, target, cpu, *, solver_limit=SOLVER_LIMIT, checker_limit=CHECKER_LIMIT):
    target.mkdir()
    verdict_path = target / "verdict.json"
    cmd = [sys.executable, POLYNOMIAL, source, "--width", str(width), "--output", verdict_path]
    solve = execute(cmd, target, "solver", solver_limit, MEMORY, cpu)
    record = {"wall_seconds": solve["wall_seconds"], "stages": [solve]}
    if solve["timed_out"]:
        return dict(record, event="TIMEOUT")
    if solve["exit_code"] or not verdict_path.is_file():
        return dict(record, event="SOLVER_FAILURE")
    verdict = json.loads(verdict_path.read_text())
    record.update(verdict=verdict, proof_bytes=verdict_path.stat().st_size,
                  artifacts={"verdict": {"path": verdict_path.name, "sha256": sha256(verdict_path)}})
    if verdict["status"] == "UNKNOWN":
        return dict(record, event="INCONCLUSIVE")
    cmd = [sys.executable, CHECKER, source, "--width", str(width), "--verdict", verdict_path]
    check = execute(cmd, target, "checker", checker_limit, MEMORY, cpu)
    good = (not check["timed_out"] and check["exit_code"] == 0 and
            f"s VERIFIED {verdict['status']}" in read_log(target, check["stdout"]).splitlines())
    record["validation"] = {"status": "VERIFIED" if good else "UNVERIFIED", "process": check}
    return dict(record, event="SOLVED" if good else "VALIDATION_FAILURE")


def write_report(output, cases, rows, repeats):
    lines = ["# Certified small multiplier verification", "",
             "Results show median solver time and median solver plus checker time in milliseconds.",
             "", "| Case | Polynomial verified | Polynomial solve / total | SAT verified | SAT solve / total |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for case in cases:
        cells = [case["id"]]
        for profile in PROFILES:
            solved = [row for row in rows if row["instance"] == case["id"] and row["profile"] == profile
                      and row["event"] == "SOLVED"]
            cells.append(f"{len(solved)}/{repeats}")
            solve = [row["wall_seconds"] * 1000 for row in solved]
            total = [t + row["validation"]["process"]["wall_seconds"] * 1000
                     for t, row in zip(solve, solved)]
            cells.append(f"{median(solve):.2f} / {median(total):.2f}" if solved else "—")
        lines.append("| " + " | ".join(cells) + " |")
    (output / "report.md").write_text("\n".join(lines) + "\n")


def run(args):
    if args.cpu not in os.sched_getaffinity(0) or not 1 <= args.repetitions <= 5:
        raise ValueError("invalid CPU or repetition count")
    trials = len(PROFILES) * len(FIXTURES) * args.repetitions
    if trials * SOLVER_LIMIT > args.core_seconds or args.core_seconds > 900:
        raise ValueError("insufficient configured solver core-seconds")
    output = args.output.resolve()
    (output / "inputs").mkdir(parents=True)
    (output / "cases").mkdir()
    tools, dependencies = artifacts(args.candidate.resolve())
    source = source_identity(tools, args.candidate.resolve())
    cases = []
    for width, architecture, mutation in FIXTURES:
        name = f"{architecture}-{width}-{mutation or 'equivalent'}"
        folder = output / "inputs" / name
        fixture(folder, width, architecture, mutation)
        cases.append({"id": name, "width": width, "expected": "DIFFERENT" if mutation else "EQUIVALENT",
                      "source": str((folder / "left.aag").relative_to(output)),
                      "query": {"miter": str((folder / "right.aag").relative_to(output))},
                      "sha256": {source.name: sha256(source) for source in folder.glob("*.aag")}})
    schedule = [(profile, case, repeat) for profile in PROFILES for case in cases
                for repeat in range(args.repetitions)]
    random.Random(950622).shuffle(schedule)
    (output / "run.json").write_text(json.dumps({
        "utc": datetime.now(timezone.utc).isoformat(), "argv": [sys.executable, *sys.argv],
        "environment": environment(args.cpu), "tools": tools, "dependencies": dependencies,
        "source": source,
        "cases": cases, "solver_core_seconds_cap": trials * SOLVER_LIMIT,
        "solver_seconds": SOLVER_LIMIT, "checker_seconds": CHECKER_LIMIT, "memory_bytes": MEMORY,
    }, indent=2) + "\n")
    rows = []
    with (output / "runs.jsonl").open("x", buffering=1) as log:
        for index, (profile, case, repeat) in enumerate(schedule):
            target = output / "cases" / f"{index:04}"
            if profile == "polynomial":
                row = run_polynomial(output / case["source"], case["width"], target, args.cpu)
                status = row.get("verdict", {}).get("status")
            else:
                row = run_case("hash", case, tools, output, target, args.cpu)
                status = {"SAT": "DIFFERENT", "UNSAT": "EQUIVALENT"}.get(row["status"])
            if row["event"] == "SOLVED" and status != case["expected"]:
                row["event"] = "UNEXPECTED_RESULT"
            row.update(profile=profile, instance=case["id"], repeat=repeat, folder=str(target.relative_to(output)))
            rows.append(row)
            log.write(json.dumps(row) + "\n")
    write_report(output, cases, rows, args.repetitions)
    return int(any(row["event"] not in ("SOLVED", "TIMEOUT", "INCONCLUSIVE") for row in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--core-seconds", type=int, required=True)
    try:
        raise SystemExit(run(parser.parse_args()))
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f"{error}\n")
