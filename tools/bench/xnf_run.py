"""Compare reified native XNF profiles with pinned Xorcle and LRUP verification."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import re
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import DEPS, ROOT, capture, sha256
from circuit_run import CHECKER_LIMIT, MEMORY, SOLVER_LIMIT
from process import execute
from profiles import failure_kind, read_log
from run import artifacts, environment, source_identity
from validate.model import read_status
from xnf_cases import samples

PIN = "09cc1c0261d2d44157086294c342f7717f7737d0"
CONFIGS = ("separate", "shared", "resolve", "xorcle")
VALIDATOR = ROOT / "tools/validate/xnf.py"


def reference():
    folder = DEPS / "src/xorcle"
    if capture(["git", "-C", str(folder), "rev-parse", "HEAD"]) != PIN or capture(
            ["git", "-C", str(folder), "status", "--porcelain", "--untracked-files=no"]):
        raise ValueError("Xorcle checkout does not match its frozen reference")
    binary, checker, flags = (folder / "build" / name for name in (
        "xorcle", "check_lrup_parity", "compile_commands.json"))
    return {"source_commit": PIN, "binary": str(binary), "binary_sha256": sha256(binary),
            "checker": str(checker), "checker_sha256": sha256(checker), "compile_commands_sha256": sha256(flags),
            "version": capture([str(binary), "--version"])}


def trial(profile, source, expected, folder, args, tools, upstream):
    folder.mkdir()
    view, cnf, proof, trace = (folder / f"query.{kind}" for kind in ("hc", "cnf", "proof", "trace"))
    candidate = profile != "xorcle"
    if candidate:
        job = [tools["candidate"]["path"], "--xnf-input", f"--xnf={profile}", "--xor=pivot",
               "--proof-format=xor-binary", "--emit-view", view, "--emit-cnf", cnf, "--proof", proof]
        if profile == "resolve":
            job += ["--emit-xnf-trace", trace]
    else:
        job = [upstream["binary"], "--seed=0", f"--proof={proof}", f"--stats-file={folder / 'xorcle.stats'}"]
    proc = execute([*job, source], folder, "solver", SOLVER_LIMIT, MEMORY, args.cpu)
    stdout, stderr = (read_log(folder, proc[key]) for key in ("stdout", "stderr"))
    row = {"solver": proc, "status": "UNKNOWN", "checker": None,
           "event": failure_kind(proc, stdout, stderr),
           "artifacts": {path.name: {"bytes": path.stat().st_size, "sha256": sha256(path)}
                         for path in (proof, view, cnf, trace) if path.is_file()}}
    if row["event"]:
        return row
    try:
        status = read_status(stdout.splitlines())
    except ValueError:
        return dict(row, event="MALFORMED_OUTPUT")
    if proc["exit_code"] != {"SAT": 10, "UNSAT": 20, "UNKNOWN": 0}[status]:
        return dict(row, event="STATUS_EXIT_MISMATCH")
    if status == "UNKNOWN":
        return dict(row, event="INCONCLUSIVE")
    if status != expected:
        return dict(row, status=status, event="UNEXPECTED_RESULT")
    for name in ("circuit_stats", "xnf_stats"):
        match = re.search(rf"^c {name} (.*)$", stderr, re.M)
        if match:
            row[name] = {k: int(v) for k, v in (item.split("=") for item in match[1].split())}
    if candidate or status == "SAT":
        check = [sys.executable, VALIDATOR, source]
        if candidate:
            check += ["--mode", profile, "--view", view]
        if profile == "resolve":
            check += ["--trace", trace]
        if status == "SAT":
            check += ["--witness", folder / proc["stdout"]]
        else:
            check += ["--cnf", cnf, "--proof", proof, "--drat", tools["drat-trim"]["path"],
                      "--cake", tools["cake_xlrup"]["path"]]
        message = f"s VERIFIED {status}"
    else:
        check = [upstream["checker"], source, proof]
        message = "OK: lines="
    result = execute(check, folder, "checker", CHECKER_LIMIT, MEMORY, args.cpu)
    accepted = (not result["timed_out"] and result["exit_code"] == 0 and any(
        line.startswith(message) for line in read_log(folder, result["stdout"]).splitlines()))
    return dict(row, status=status, event="SOLVED" if accepted else "VALIDATION_FAILURE", checker=result)


def run(args):
    fixture = list(samples())
    cost = len(fixture) * len(CONFIGS) * args.repetitions * SOLVER_LIMIT
    if args.cpu not in os.sched_getaffinity(0) or not 1 <= args.repetitions <= 5 or not cost <= args.core_seconds <= 900:
        raise ValueError("invalid bench affinity, repetitions or core-second budget")
    root = args.output.resolve()
    (root / "inputs").mkdir(parents=True)
    (root / "cases").mkdir()
    upstream = reference()
    binary = args.candidate.resolve()
    tools, deps = artifacts(binary)
    source = source_identity(tools, binary)
    cases = {}
    for name, expected, query in fixture:
        path = root / "inputs" / f"{name}.xnf"
        path.write_text(query, encoding="ascii")
        cases[name] = (path, expected)
    (root / "run.json").write_text(json.dumps({
        "utc": datetime.now(timezone.utc).isoformat(), "command": sys.argv, "source": source, "tools": tools,
        "build": deps, "xorcle": upstream, "environment": environment(args.cpu),
        "inputs": {key: {"path": str(path.relative_to(root)), "sha256": sha256(path), "expected": expected}
                   for key, (path, expected) in cases.items()},
        "limits": {"solver_seconds": SOLVER_LIMIT, "checker_seconds": CHECKER_LIMIT,
                   "memory_bytes": MEMORY, "solver_core_seconds": cost},
    }, indent=2) + "\n")
    schedule = [(case, profile, repeat) for case in cases for profile in CONFIGS for repeat in range(args.repetitions)]
    random.Random(546311).shuffle(schedule)
    print(f"{len(schedule)} trials, up to {cost:g} solver core-seconds", flush=True)
    rows = []
    with (root / "runs.jsonl").open("x", buffering=1) as log:
        for i, (name, profile, repeat) in enumerate(schedule):
            folder = root / "cases" / f"{i:04}"
            path, expected = cases[name]
            row = trial(profile, path, expected, folder, args, tools, upstream)
            row.update(case=name, profile=profile, repeat=repeat, folder=str(folder.relative_to(root)))
            rows.append(row)
            log.write(json.dumps(row) + "\n")
            if row["event"] not in {"SOLVED", "TIMEOUT", "INCONCLUSIVE"}:
                print(name, profile, row["event"], folder, flush=True)
    lines = ["# Certified native XNF comparison", "",
             "| Case | Profile | Verified | Solve (ms) | With checker (ms) | CNF clauses |",
             "| --- | --- | ---: | ---: | ---: | ---: |"]
    for case in cases:
        for profile in CONFIGS:
            solved = [r for r in rows if (r["case"], r["profile"], r["event"]) == (case, profile, "SOLVED")]
            metrics = ["—", "—", "—"]
            if solved:
                metrics = [f"{median(r['solver']['wall_seconds'] for r in solved) * 1000:.2f}",
                           f"{median(r['solver']['wall_seconds'] + r['checker']['wall_seconds'] for r in solved) * 1000:.2f}",
                           str(solved[0].get("circuit_stats", {}).get("cnf_clauses", "—"))]
            lines.append("| " + " | ".join([case, profile, f"{len(solved)}/{args.repetitions}", *metrics]) + " |")
    (root / "report.md").write_text("\n".join(lines) + "\n")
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
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"{error}\n")
