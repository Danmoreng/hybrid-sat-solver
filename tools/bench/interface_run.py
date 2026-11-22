"""Measure exact local Boolean projection against flat solving and four cubes."""
import argparse
from datetime import datetime, timezone
from itertools import product
import json
import os
from pathlib import Path
import random
from statistics import median
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import ROOT, sha256
sys.path.insert(0, str(ROOT / "tools/validate"))
from interface import partition
from model import read_model, read_status
from generate import cube_guarded, encode
from process import execute
from profiles import failure_kind, read_log, run_case
from run import artifacts, environment, source_identity

PROFILES = ("cubes-flat", "cubes-lookahead", "project")
FIXTURES = (
    ("unique-large-unsat", 72, -1, (True, True), False, "UNSAT"),
    ("unique-late-sat", 42, 3, (True, True), False, "SAT"),
    ("two-patterns-unsat", 52, 0, (True, None), False, "UNSAT"),
    ("all-patterns-sat", 42, 0, (None, None), False, "SAT"),
    ("empty-projection", 52, 3, (True, True), True, "UNSAT"),
)


def fixture(vertices, sat_cube, needed, empty):
    variables, right = cube_guarded(dict(vertices=vertices, seed=861049, sat_cube=sat_cube))
    left = []

    def equation(ids, rhs):
        for values in product((False, True), repeat=len(ids)):
            if sum(values) % 2 != rhs:
                left.append([-var if value else var for var, value in zip(ids, values)])

    for index, value in enumerate(needed, 1):
        a, b = variables + 2 * index - 1, variables + 2 * index
        equation((index, a, b), True if value is None else value)
        if value is not None:
            equation((a, b), False)
    if empty:
        equation((variables + 1, variables + 2), True)
    return encode(variables + 4, left + right), len(left)


def packed_projection(layout):
    lanes = 1 << len(layout.local)
    full = (1 << lanes) - 1
    planes = {}
    for index, var in enumerate(layout.local):
        width = 1 << index
        run = ((1 << width) - 1) << width
        planes[var] = full // ((1 << (2 * width)) - 1) * run
    admitted = full
    for row in layout.prefix:
        satisfy = 0
        for lit in row:
            bits = planes[abs(lit)]
            satisfy |= bits if lit > 0 else full ^ bits
        admitted &= satisfy
    witnesses = {}
    for pattern in range(1 << len(layout.interface)):
        mask = admitted
        for index, var in enumerate(layout.interface):
            mask &= planes[var] if pattern & (1 << index) else full ^ planes[var]
        if mask:
            least = (mask & -mask).bit_length() - 1
            witnesses[pattern] = {var: bool(least & (1 << i)) for i, var in enumerate(layout.local)}
    return witnesses


def conditioned_suffix(layout, pattern):
    scope = {var: bool(pattern & (1 << k)) for k, var in enumerate(layout.interface)}
    simplified = []
    for row in layout.suffix:
        remaining = []
        for lit in row:
            value = scope.get(abs(lit))
            if value is None:
                remaining.append(lit)
            elif value == (lit > 0):
                break
        else:
            simplified.append(remaining)
    return encode(layout.variables, simplified)


def project(source, left_rows, expected, target, tools, limits):
    target.mkdir()
    began = time.monotonic()
    deadline = began + limits["solver_wall_seconds"]
    layout = partition(source, left_rows)
    assignments = packed_projection(layout)
    artifact = target / "projection.json"
    leaves, proofs = [], {}
    status = "UNSAT"
    event = None
    for pattern, primary in assignments.items():
        filename = f"leaf-{pattern:02d}"
        residual, proof = (target / f"{filename}.{suffix}" for suffix in ("cnf", "proof"))
        residual.write_text(conditioned_suffix(layout, pattern), encoding="ascii")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            event = "TIMEOUT"
            break
        command = [tools["candidate"]["path"], "--xor=pivot", "--proof-format=xor-binary",
                   "--proof", proof, residual]
        proc = execute(command, target, filename, remaining, limits["memory_bytes"], limits["cpu"])
        leaves.append(proc)
        stdout, stderr = (read_log(target, proc[key]) for key in ("stdout", "stderr"))
        event = failure_kind(proc, stdout, stderr)
        if event:
            break
        try:
            status = read_status(stdout.splitlines())
        except ValueError:
            event = "MALFORMED_OUTPUT"
            break
        if proc["exit_code"] != {"SAT": 10, "UNSAT": 20, "UNKNOWN": 0}[status]:
            event = "STATUS_EXIT_MISMATCH"
            break
        if status == "UNKNOWN":
            event = "INCONCLUSIVE"
            break
        if status == "SAT":
            model = read_model(stdout.splitlines(), layout.variables)
            if len(model) != layout.variables:
                event = "UNEXPECTED_MODEL"
                break
            model.update(primary)
            witness = target / "witness.out"
            bits = [str(var if model[var] else -var) for var in range(1, layout.variables + 1)]
            witness.write_text("s SATISFIABLE\nv " + " ".join([*bits, "0"]) + "\n")
            break
        proofs[str(pattern)] = sha256(proof)
    if not event and status == "UNSAT":
        artifact.write_text(json.dumps({"version": 1, "sha256": sha256(source), "left_rows": left_rows,
                                        "interface": list(layout.interface), "proofs": proofs}) + "\n")
    wall = time.monotonic() - began
    row = {"wall_seconds": wall, "event": event, "status": status if not event else "UNKNOWN",
           "leaves": leaves, "allowed_patterns": list(assignments), "checker": None, "checked_seconds": None}
    if event:
        return row
    if wall > limits["solver_wall_seconds"]:
        return dict(row, event="TIMEOUT", status="UNKNOWN")
    if status != expected:
        return dict(row, event="UNEXPECTED_RESULT")
    if status == "SAT":
        cmd = [sys.executable, ROOT / "tools/validate/model.py", source, target / "witness.out"]
    else:
        cmd = [sys.executable, ROOT / "tools/validate/interface.py", source, artifact, "--left-rows", str(left_rows),
               "--drat", tools["drat-trim"]["path"], "--cake", tools["cake_xlrup"]["path"]]
    check = execute(cmd, target, "checker", limits["checker_wall_seconds"], limits["memory_bytes"], limits["cpu"])
    good = (not check["timed_out"] and check["exit_code"] == 0 and
            f"s VERIFIED {status}" in read_log(target, check["stdout"]).splitlines())
    return dict(row, checker=check, event="SOLVED" if good else "VALIDATION_FAILURE",
                checked_seconds=wall + check["wall_seconds"] if good else None)


def run(args):
    budget = len(FIXTURES) * len(PROFILES) * args.repetitions * 2
    if args.cpu not in os.sched_getaffinity(0) or not 1 <= args.repetitions <= 5 or not budget <= args.core_seconds <= 900:
        raise ValueError("invalid CPU, repetition count or core-second budget")
    host = environment(args.cpu)
    os.sched_setaffinity(0, {args.cpu})
    root = args.output.resolve()
    (root / "inputs").mkdir(parents=True)
    (root / "cases").mkdir()
    binary = args.candidate.resolve()
    tools, build = artifacts(binary)
    cases = {}
    for name, vertices, eligible, needed, empty, status in FIXTURES:
        query, left = fixture(vertices, eligible, needed, empty)
        path = root / "inputs" / f"{name}.cnf"
        path.write_text(query, encoding="ascii")
        cases[name] = (path, left, status)
    limits = {"solver_wall_seconds": 2.0, "checker_wall_seconds": 60.0, "memory_bytes": 8 * 1024**3, "cpu": args.cpu}
    (root / "run.json").write_text(json.dumps({
        "utc": datetime.now(timezone.utc).isoformat(), "argv": sys.argv, "tools": tools, "build": build,
        "source": source_identity(tools, binary), "environment": host, "limits": limits, "core_seconds": budget,
        "cases": {name: {"sha256": sha256(path), "left_rows": left, "expected": expected}
                  for name, (path, left, expected) in cases.items()},
    }, indent=2) + "\n")
    schedule = [(case, profile, repeat) for case in cases for profile in PROFILES for repeat in range(args.repetitions)]
    random.Random(861061).shuffle(schedule)
    rows = []
    with (root / "runs.jsonl").open("x", buffering=1) as log:
        for index, (case, profile, repeat) in enumerate(schedule):
            path, left_rows, expected = cases[case]
            target = root / "cases" / f"{index:04}"
            if profile == "project":
                row = project(path, left_rows, expected, target, tools, limits)
            else:
                row = run_case(profile, tools, path, target, limits, expected=expected)
                elapsed = row["process"]["wall_seconds"]
                row.update(wall_seconds=elapsed,
                           checked_seconds=elapsed + row["validation"]["process"]["wall_seconds"]
                           if row["event"] == "SOLVED" else None)
            row.update(case=case, profile=profile, repeat=repeat, folder=str(target.relative_to(root)))
            rows.append(row)
            log.write(json.dumps(row) + "\n")
            if row["event"] not in {"SOLVED", "TIMEOUT", "INCONCLUSIVE"}:
                print(case, profile, row["event"], flush=True)
    report = ["# Local interface projection", "", "| Case | Profile | Verified | Solve (ms) | With checker (ms) |",
              "| --- | --- | ---: | ---: | ---: |"]
    for case in cases:
        for profile in PROFILES:
            solved = [r for r in rows if (r["case"], r["profile"], r["event"]) == (case, profile, "SOLVED")]
            values = [f"{1000 * median(r[key] for r in solved):.2f}" for key in (
                "wall_seconds", "checked_seconds")] if solved else ["—", "—"]
            report.append("| " + " | ".join([case, profile, f"{len(solved)}/{args.repetitions}", *values]) + " |")
    (root / "report.md").write_text("\n".join(report) + "\n")
    return int(any(r["event"] not in {"SOLVED", "TIMEOUT", "INCONCLUSIVE"} for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--repetitions", type=int, default=4)
    parser.add_argument("--core-seconds", type=int, required=True)
    try:
        raise SystemExit(run(parser.parse_args()))
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f"{error}\n")
