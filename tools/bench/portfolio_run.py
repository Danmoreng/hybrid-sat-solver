"""Measure certified one-core runs and equal-core process portfolios."""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import random
import select
from statistics import median
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import ROOT, sha256
from generate import generate_case
from process import launch_process, reap_process
from profiles import PROFILES, checker_result, failure_kind, read_log, solver_argv
from public_corpus import physical_core
from run import artifacts, environment, source_identity
from validate.model import read_status

FIXTURES = {
    "local-search-gate": ("walk-gate-550",),
    "algebraic-branching": ("branch-guarded-112-unsat", "branch-affine-sat"),
    "local-search": ("walk-pigeon-8",),
    "symmetry": ("symmetry-affine-44-unsat",),
    "frontier": ("frontier-path-640-unsat",),
    "abstraction": ("abstraction-attached-php6",),
}
LANES = {
    "candidate-1": (("adaptive-structured", 0),),
    "cadical-1": (("cadical-full", 0),),
    "kissat-1": (("kissat", 0),),
    "cadical-2": (("cadical-full", 0), ("cadical-full", 1)),
    "kissat-2": (("kissat", 0), ("kissat", 1)),
    "mixed-2": (("adaptive-structured", 0), ("kissat", 1)),
}
GOOD = {"SOLVED", "TIMEOUT", "INCONCLUSIVE", "CANCELLED"}


def case_specifications():
    for suite, names in FIXTURES.items():
        choices = json.loads((ROOT / "benchmarks" / f"{suite}.json").read_text())
        index = {item["id"]: item for item in choices}
        for name in names:
            yield index[name]


def inspect_worker(record, folder):
    proc = record["process"]
    stdout, stderr = (read_log(folder, proc[key]) for key in ("stdout", "stderr"))
    failure = failure_kind(proc, stdout, stderr)
    if failure:
        return failure
    try:
        status = read_status(stdout.splitlines())
    except ValueError:
        return "MALFORMED_OUTPUT"
    record["status"] = status
    if proc["exit_code"] != {"SAT": 10, "UNSAT": 20, "UNKNOWN": 0}[status]:
        return "STATUS_EXIT_MISMATCH"
    return "SOLVED" if status in {"SAT", "UNSAT"} else "INCONCLUSIVE"


def run_lane(lane, tools, formula, target, cpus, limits, expected):
    target.mkdir()
    active = {}
    workers = []
    poll = select.poll()
    winner = None
    first_answer = None
    start = time.monotonic()
    deadline = start + limits["solver_wall_seconds"]

    def collect(fd, event=None):
        index, proc, launched = active.pop(fd)
        poll.unregister(fd)
        os.close(fd)
        row = workers[index]
        row["process"]["timed_out"] = event == "TIMEOUT"
        reap_process(proc, row["process"], launched)
        row["event"] = event or inspect_worker(row, target / row["folder"])
        return index, row

    try:
        for index, (profile, seed) in enumerate(lane):
            work = target / f"worker-{index}"
            work.mkdir()
            tool, proof_format = PROFILES[profile]
            proof = work / f"result.{proof_format}"
            argv = solver_argv(profile, tools, formula, proof)
            flag = "--local-search=adaptive" if tool == "candidate" else f"--seed={seed}"
            argv.insert(1, flag)
            proc, process, launched = launch_process(argv, work, "solver", limits["solver_wall_seconds"],
                                                     limits["memory_bytes"], cpus[index])
            row = {"profile": profile, "seed": seed, "cpu": cpus[index], "folder": work.name,
                   "proof": proof.name, "format": proof_format, "process": process, "status": "UNKNOWN",
                   "event": "LAUNCH_ERROR" if proc is None else None}
            workers.append(row)
            if proc is None:
                continue
            try:
                fd = os.pidfd_open(proc.pid)
            except OSError:
                reap_process(proc, process, launched)
                raise
            active[fd] = (index, proc, launched)
            poll.register(fd, select.POLLIN)
        while active and winner is None:
            remaining_ms = max(0, math.ceil((deadline - time.monotonic()) * 1000))
            ready = poll.poll(remaining_ms)
            observed = time.monotonic()
            if not ready or observed > deadline:
                break
            for fd, _ in ready:
                index, row = collect(fd)
                if row["event"] == "SOLVED":
                    winner = index
                    first_answer = observed - start
                    break
    finally:
        for fd in list(active):
            collect(fd, "CANCELLED" if winner is not None else "TIMEOUT")
    wall = time.monotonic() - start
    memory = [w["process"]["peak_rss_kib"] or 0 for w in workers]
    result = {"wall_seconds": wall, "first_answer_seconds": first_answer, "winner": winner,
              "cores": len(lane), "cpu_seconds": sum(w["process"]["cpu_seconds"] or 0 for w in workers),
              "largest_worker_rss_kib": max(memory), "combined_peak_upper_kib": sum(memory),
              "workers": workers, "validation": None, "verified_seconds": None}
    for row in workers:
        file = target / row["folder"] / row["proof"]
        row["proof_artifact"] = {"bytes": file.stat().st_size, "sha256": sha256(file)} if file.is_file() else None
    if winner is None:
        events = {r["event"] for r in workers}
        event = "WORKER_ERROR" if events - GOOD else "TIMEOUT" if "TIMEOUT" in events else "INCONCLUSIVE"
        return dict(result, event=event, status="UNKNOWN")
    row = workers[winner]
    folder = target / row["folder"]
    checked = checker_result(row["status"], row["format"], tools, formula, folder / row["proof"], folder,
                             dict(limits, cpu=row["cpu"]), False)
    if expected and row["status"] != expected:
        event = "WRONG_ANSWER"
    elif checked["status"] != "VERIFIED":
        event = "VALIDATION_FAILURE"
    else:
        event = "SOLVED"
        result["verified_seconds"] = wall + checked["process"]["wall_seconds"]
    return dict(result, event=event, status=row["status"], validation=checked)


def report(path, rows):
    lines = ["# Solver portfolios", "",
             "Medians include process launch and loser cleanup. CPU work sums all solver workers.",
             "", "| Case | Lane | Cores | Certified | Time (ms) | Verified (ms) | CPU work (ms) | RSS upper (MiB) |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for case in dict.fromkeys(row["case"] for row in rows):
        for label, lane in LANES.items():
            selected = [r for r in rows if (r["case"], r["lane"]) == (case, label)]
            solved = [r for r in selected if r["event"] == "SOLVED"]
            columns = [case, label, str(len(lane)), f"{len(solved)}/{len(selected)}"]
            for key, scale in (("wall_seconds", 1000), ("verified_seconds", 1000), ("cpu_seconds", 1000),
                               ("combined_peak_upper_kib", 1 / 1024)):
                columns.append(f"{median(r[key] for r in solved) * scale:.2f}" if solved else "—")
            lines.append("| " + " | ".join(columns) + " |")
    path.write_text("\n".join(lines) + "\n")


def run(args):
    if (len(args.cpus) != 2 or not set(args.cpus) <= os.sched_getaffinity(0)
            or len({physical_core(cpu) for cpu in args.cpus}) != 2 or not 1 <= args.repetitions <= 6):
        raise ValueError("supply two logical CPUs on separate physical cores and one to six repetitions")
    specs = list(case_specifications())
    solver_limit = 2
    budget = len(specs) * args.repetitions * sum(map(len, LANES.values())) * solver_limit
    if budget > args.core_seconds or args.core_seconds > 900:
        raise ValueError(f"the schedule requires up to {budget} core-seconds")
    root = args.output.resolve()
    (root / "inputs").mkdir(parents=True)
    (root / "cases").mkdir()
    candidate = args.candidate.resolve(strict=True)
    tools, deps = artifacts(candidate)
    source = source_identity(tools, candidate)
    cases = {}
    for spec in specs:
        cnf, _ = generate_case(spec)
        path = root / "inputs" / f"{spec['id']}.cnf"
        path.write_text(cnf, encoding="ascii")
        cases[spec["id"]] = (path, spec.get("expected_status"))
    limits = {"solver_wall_seconds": solver_limit, "checker_wall_seconds": 60, "memory_bytes": 2 * 1024**3}
    (root / "run.json").write_text(json.dumps({
        "utc": datetime.now(timezone.utc).isoformat(), "argv": sys.argv, "source": source, "tools": tools,
        "dependencies": deps, "profiles": LANES, "environment": [environment(cpu) for cpu in args.cpus],
        "inputs": {name: {"path": str(path.relative_to(root)), "sha256": sha256(path), "expected": expected}
                   for name, (path, expected) in cases.items()},
        "limits": limits, "maximum_solver_core_seconds": budget,
    }, indent=2) + "\n")
    schedule = [(name, label, repeat) for name in cases for label in LANES for repeat in range(args.repetitions)]
    random.Random(891171).shuffle(schedule)
    print(f"{len(schedule)} trials, at most {budget} solver core-seconds", flush=True)
    rows = []
    with (root / "runs.jsonl").open("x", buffering=1) as log:
        for index, (name, label, repeat) in enumerate(schedule):
            target = root / "cases" / f"{index:04}"
            formula, expected = cases[name]
            cpus = args.cpus if len(LANES[label]) == 1 or repeat % 2 == 0 else args.cpus[::-1]
            row = run_lane(LANES[label], tools, formula, target, cpus, limits, expected)
            row.update(case=name, lane=label, repeat=repeat, folder=str(target.relative_to(root)))
            rows.append(row)
            log.write(json.dumps(row) + "\n")
            if row["event"] not in GOOD or any(w["event"] not in GOOD for w in row["workers"]):
                print(name, label, row["event"], [w["event"] for w in row["workers"]], flush=True)
    report(root / "report.md", rows)
    return int(any(r["event"] not in GOOD or any(w["event"] not in GOOD for w in r["workers"]) for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cpus", type=int, nargs=2, required=True)
    parser.add_argument("--repetitions", type=int, default=4)
    parser.add_argument("--core-seconds", type=int, required=True)
    args = parser.parse_args()
    try:
        raise SystemExit(run(args))
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f"{error}\n")
