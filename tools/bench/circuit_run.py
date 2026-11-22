"""Compare AIGER source pipelines with checked circuit models and miter certificates."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import re
import shutil
from statistics import median
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import ROOT, sha256
from circuit_cases import materialize
from process import execute
from profiles import failure_kind, read_log
from run import artifacts, environment, source_identity
from validate.model import read_status

PROFILES = ("off", "hash", "rewrite", "sweep", "abc")
SOLVER_LIMIT = 2.0
CHECKER_LIMIT = 60.0
MEMORY = 8 * 1024**3


def flags(query, root):
    args = []
    if "miter" in query:
        args.extend(["--miter", root / query["miter"]])
    for expected in query.get("expect", []):
        args.extend(["--expect", expected])
    for assumption in query.get("assume", []):
        args.extend(["--assume", str(assumption)])
    return args


def stage(argv, target, label, deadline, cpu, *, cwd=None):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None, "TIMEOUT"
    result = execute(argv, target, label, remaining, MEMORY, cpu, cwd=cwd)
    stdout, stderr = (read_log(target, result[key]) for key in ("stdout", "stderr"))
    return result, failure_kind(result, stdout, stderr)


def run_case(profile, instance, tools, root, case, cpu, *, solver_limit=SOLVER_LIMIT, arithmetic=False):
    source = root / instance["source"]
    query_args = flags(instance["query"], root)
    exe = tools["candidate"]["path"]
    checker = ROOT / "tools/validate/circuit.py"
    artifacts_paths = {name: case / path for name, path in (
        ("view", "query.hc"), ("cnf", "query.cnf"), ("proof", "query.drat"))}
    case.mkdir()
    start = time.monotonic()
    deadline = start + solver_limit
    record = {"stages": [], "status": "UNKNOWN", "event": None, "validation": None,
              "proof_bytes": None, "circuit_stats": None}
    solve_source, solve_args = source, query_args
    if profile == "abc":
        original = case / "abc-input.aig"
        simplified = case / "abc-output.aig"
        # ABC paths are constant filenames in the per-case working directory.
        script = ("read_aiger abc-input.aig; strash; balance; rewrite; refactor; "
                  "rewrite -z; balance; write_aiger abc-output.aig")
        steps = [
            ("compile", [exe, "--aiger", "--compile-only", "--emit-aig", original, *query_args, source]),
            ("abc", [tools["abc"]["path"], "-c", script]),
        ]
        for name, argv in steps:
            process, event = stage(argv, case, name, deadline, cpu, cwd=case if name == "abc" else None)
            if process:
                record["stages"].append(process)
            if event or process["exit_code"]:
                record.update(event=event or "STAGE_ERROR", wall_seconds=time.monotonic() - start)
                return record
        if not simplified.is_file():
            record.update(event="MISSING_ABC_OUTPUT", wall_seconds=time.monotonic() - start)
            return record
        solve_source, solve_args = simplified, ["--expect", "0=1"]

    job = [exe, "--aiger", f"--copt={profile if profile != 'abc' else 'off'}", *solve_args,
           "--emit-view", artifacts_paths["view"], "--emit-cnf", artifacts_paths["cnf"],
           "--proof", artifacts_paths["proof"], solve_source]
    if arithmetic:
        proof = case / "arithmetic.proof"
        job[-1:-1] = ["--arithmetic-proof", proof]
    process, event = stage(job, case, "solver", deadline, cpu)
    record["wall_seconds"] = time.monotonic() - start
    if process:
        record["stages"].append(process)
    if event or record["wall_seconds"] > solver_limit:
        record["event"] = event or "TIMEOUT"
        return record
    stdout = read_log(case, process["stdout"])
    try:
        status = read_status(stdout.splitlines())
    except ValueError:
        record["event"] = "MALFORMED_OUTPUT"
        return record
    record["status"] = status
    if process["exit_code"] != {"SAT": 10, "UNSAT": 20, "UNKNOWN": 0}[status]:
        record["event"] = "STATUS_EXIT_MISMATCH"
        return record
    if status == "UNKNOWN":
        record["event"] = "INCONCLUSIVE"
        return record
    stats = re.search(r"^c circuit_stats (.*)$", read_log(case, process["stderr"]), re.M)
    if stats:
        record["circuit_stats"] = {key: int(value) for key, value in (f.split("=") for f in stats[1].split())}
    phases = re.search(r"^c phase_seconds (.*)$", read_log(case, process["stderr"]), re.M)
    if phases:
        record["phase_seconds"] = {key: float(value) for key, value in (f.split("=") for f in phases[1].split())}
    validate = [sys.executable, checker, source, *query_args]
    if status == "SAT":
        validate.extend(["--witness", case / process["stdout"]])
    elif arithmetic and proof.is_file() and proof.stat().st_size:
        validate.extend(["--arithmetic-proof", proof])
        record["proof_bytes"] = proof.stat().st_size
        artifacts_paths["arithmetic"] = proof
    else:
        for label, file in artifacts_paths.items():
            validate.extend([f"--{label}", file])
        validate.extend(["--cadical", tools["cadical"]["path"], "--drat", tools["drat-trim"]["path"],
                         "--work", case / "bridge"])
        if artifacts_paths["proof"].is_file():
            record["proof_bytes"] = artifacts_paths["proof"].stat().st_size
    checked = execute(validate, case, "checker", CHECKER_LIMIT, MEMORY, cpu)
    good = (not checked["timed_out"] and checked["exit_code"] == 0 and
            f"s VERIFIED {status}" in read_log(case, checked["stdout"]).splitlines())
    record["validation"] = {"status": "VERIFIED" if good else "UNVERIFIED", "process": checked}
    record["event"] = "SOLVED" if good else "VALIDATION_FAILURE"
    record["artifacts"] = {label: {"path": path.name, "sha256": sha256(path)}
                           for label, path in artifacts_paths.items() if path.is_file()}
    return record


def report(path, trials, instances, repeats):
    lines = ["# Circuit source pipeline measurements", "",
             "Solver wall includes parsing, circuit passes, encoding, proof production and all ABC stages.",
             "Model and certificate validation are timed separately. PAR-2 uses the two-second solver limit.", "",
             "| Profile | Verified | Timeout | Other | Median suite PAR-2 (s) |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for profile in PROFILES:
        rows = [r for r in trials if r["profile"] == profile]
        counts = Counter(r["event"] for r in rows)
        scores = [sum(r["wall_seconds"] if r["event"] == "SOLVED" else 2 * SOLVER_LIMIT
                      for r in rows if r["repeat"] == repeat) for repeat in range(repeats)]
        lines.append(f"| {profile} | {counts['SOLVED']}/{len(rows)} | {counts['TIMEOUT']} | "
                     f"{len(rows)-counts['SOLVED']-counts['TIMEOUT']} | {median(scores):.5f} |")
    lines.extend(["", "| Case | " + " | ".join(PROFILES) + " |", "| --- |" + " ---: |" * len(PROFILES)])
    for instance in instances:
        cells = []
        for profile in PROFILES:
            rows = [row for row in trials if row["profile"] == profile and row["instance"] == instance["id"]]
            solved = [1000 * r["wall_seconds"] for r in rows if r["event"] == "SOLVED"]
            stats = next((r["circuit_stats"] for r in rows if r["event"] == "SOLVED"), None)
            nodes = f", {stats['live_nodes']} gates" if stats else ""
            value = f"{median(solved):.2f} ms" if solved else "—"
            cells.append(f"{value} ({len(solved)}/{repeats}{nodes})")
        lines.append("| " + " | ".join([instance["id"], *cells]) + " |")
    path.write_text("\n".join(lines) + "\n")


def pinned_cases(path):
    manifest = json.loads(path.read_text())
    if manifest["schema"] != 1:
        raise ValueError("unsupported circuit holdout schema")
    for item in manifest["cases"]:
        directory = path.parent / item["directory"]
        files = {aag.name: sha256(aag) for aag in sorted(directory.glob("*.aag"))}
        if files != item["source_files"] or "left.aag" not in files:
            raise ValueError(f"circuit holdout changed for {item['id']}")
        yield item["id"], item["family"], item["parameters"], directory, item["query"]


def run(args):
    if args.cpu not in os.sched_getaffinity(0) or not 1 <= args.repetitions <= 5:
        raise ValueError("invalid CPU or repetition count")
    tools, dependencies = artifacts(args.candidate.resolve())
    source = source_identity(tools, args.candidate.resolve())
    output = args.output.resolve()
    output.mkdir(parents=True)
    scratch = output / "generated"
    inputs = output / "inputs"
    inputs.mkdir()
    cases = output / "cases"
    cases.mkdir()
    instances = []
    fixtures = pinned_cases(args.manifest) if args.manifest else materialize(scratch)
    for name, family, parameters, directory, query in fixtures:
        files = {}
        for path in sorted(directory.glob("*.aag")):
            digest = sha256(path)
            target = inputs / f"{digest}.aag"
            shutil.copyfile(path, target)
            files[path.name] = {"path": str(target.relative_to(output)), "sha256": digest}
        if "miter" in query:
            query["miter"] = files[query["miter"]]["path"]
        instances.append({"id": name, "family": family, "parameters": parameters, "query": query,
                          "source": files["left.aag"]["path"], "inputs": files})
    if not args.manifest:
        shutil.rmtree(scratch)
    schedule = [(profile, instance, repeat) for profile in PROFILES for instance in instances
                for repeat in range(args.repetitions)]
    ceiling = len(schedule) * SOLVER_LIMIT
    if ceiling > args.core_seconds or args.core_seconds > 900:
        raise ValueError(f"source pipeline budget {ceiling:g} exceeds allowed core-seconds")
    random.Random(310081).shuffle(schedule)
    (output / "run.json").write_text(json.dumps({
        "source": source, "dependencies": dependencies, "tools": tools,
        "checker_sha256": sha256(ROOT / "tools/validate/circuit.py"), "timing_regime": "source_problem_end_to_end",
        "input_manifest_sha256": sha256(args.manifest) if args.manifest else None,
        "started_utc": datetime.now(timezone.utc).isoformat(), "argv": [sys.executable, *sys.argv],
        "environment": environment(args.cpu), "inputs": instances, "preflight_core_seconds": ceiling,
        "limits": {"solver_seconds": SOLVER_LIMIT, "checker_seconds": CHECKER_LIMIT, "memory_bytes": MEMORY},
    }, indent=2) + "\n")
    print(f"{len(schedule)} trials; at most {ceiling:g} solver core-seconds", flush=True)
    trials = []
    with (output / "runs.jsonl").open("x", buffering=1) as log:
        for index, (profile, instance, repeat) in enumerate(schedule):
            case = cases / f"{index:04}"
            row = run_case(profile, instance, tools, output, case, args.cpu)
            row.update(profile=profile, instance=instance["id"], repeat=repeat,
                       folder=str(case.relative_to(output)))
            trials.append(row)
            log.write(json.dumps(row) + "\n")
            if row["event"] not in ("SOLVED", "TIMEOUT", "INCONCLUSIVE"):
                print(profile, instance["id"], row["event"], case, flush=True)
    report(output / "report.md", trials, instances, args.repetitions)
    return int(any(r["event"] not in ("SOLVED", "TIMEOUT", "INCONCLUSIVE") for r in trials))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--repetitions", type=int, default=4)
    cli.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    cli.add_argument("--core-seconds", type=int, default=320)
    try:
        sys.exit(run(cli.parse_args()))
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        cli.exit(2, f"{error}\n")
