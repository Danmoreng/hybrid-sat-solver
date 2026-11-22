"""Freeze and run matched post-M12 performance experiments."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path
import random
from statistics import median
import sys

from circuit_run import run_case as circuit_trial
from run import ROOT, artifacts, environment, load_suite, need, run_case, sha256


BASE = "2b88ce6"
BASE_SHA256 = "040dd6ca66f4eaeea014376a88ca131628089afa7d0376cfd185ccfb3298a537"
BASE_PROFILES = ("adaptive-structured-gated", "kissat", "cadical-full", "cms-default", "cms-parity")
ORDER_SEED = 220261123
MEMORY = 8 * 1024**3


def dump(path, contents):
    path.write_text(json.dumps(contents, indent=2) + "\n")


def analogue(manifest):
    historical = defaultdict(list)
    with (ROOT / "docs/cnf-recovery-trials.csv").open() as stream:
        for row in csv.DictReader(stream):
            if row["lane"] == "suite" and row["profile"] == "new" and row["event"] == "SOLVED":
                historical[row["case"]].append(float(row["solver_wall_seconds"]))
    cases = []
    for row in load_suite("analogue30", manifest, False)["instances"]:
        name = row["instance_id"]
        repeats = 11 if historical[name] and median(historical[name]) < 1 else 3
        cases.append(dict(id=name, family=row["source_family"], status=row.get("expected_status"), repeats=repeats,
                          files={"source": {"path": row["path"], "sha256": row["sha256"]}}))
    return cases


def safe_path(root, relative):
    path = (root / relative).resolve()
    need(path.is_relative_to(root), f"input outside manifest directory: {relative}")
    return path


def check_inputs(manifest, lock):
    for case in lock["cases"]:
        for identity in case["files"].values():
            path = safe_path(manifest.parent, identity["path"])
            need(path.is_file() and sha256(path) == identity["sha256"], f"changed input: {path}")


def compact(row, profile, case, repeat, timeout):
    result = row["event"]
    solver = row["wall_seconds"] if "wall_seconds" in row else row["process"]["wall_seconds"]
    validation = row.get("validation") or {}
    checker = (validation.get("process") or {}).get("wall_seconds")
    proof = (row.get("proof") or {}).get("bytes", row.get("proof_bytes"))
    return dict(case=case["id"], family=case["family"], profile=profile, repeat=repeat,
                status=row["status"], event=result, solver_seconds=solver, checker_seconds=checker,
                proof_bytes=proof, par2_seconds=solver if result == "SOLVED" else 2 * timeout)


def polynomial_trial(source, target, width, folder, limits):
    sys.path.insert(0, str(ROOT / "tools/validate"))
    from validate.circuit import evaluate, read_aiger
    from multiplier_run import run_polynomial

    folder.mkdir(parents=True)
    stages = []
    row = {"wall_seconds": 0, "status": "UNKNOWN", "proof_bytes": 0, "polynomial_stages": stages}
    checked = 0
    for label, path in (("left", source), ("right", target)):
        remaining = limits["solver_wall_seconds"] - row["wall_seconds"]
        if remaining <= 0:
            return dict(row, event="TIMEOUT")
        checker_limit = limits["checker_wall_seconds"] - checked
        if checker_limit <= 0:
            return dict(row, event="VALIDATION_FAILURE")
        record = run_polynomial(path, width, folder / label, limits["cpu"],
                                solver_limit=remaining, checker_limit=checker_limit)
        stages.append(record)
        row["wall_seconds"] += record["wall_seconds"]
        row["proof_bytes"] += record.get("proof_bytes", 0)
        checked += (record.get("validation") or {}).get("process", {}).get("wall_seconds", 0)
        if record["event"] != "SOLVED":
            return dict(row, event=record["event"])

    verdicts = [record["verdict"] for record in stages]
    status = "UNSAT"
    for verdict in verdicts:
        assignment = verdict["assignment"]
        if verdict["status"] == "DIFFERENT":
            bits = [bool(assignment & (1 << i)) for i in range(2 * width)]
            if evaluate(read_aiger(source), bits) == evaluate(read_aiger(target), bits):
                return dict(row, event="INCONCLUSIVE")
            status = "SAT"
    return dict(row, event="SOLVED", status=status,
                validation={"status": "VERIFIED", "process": {"wall_seconds": checked}})


def report(out, records):
    with (out / "trials.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(stream, records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    by_profile = defaultdict(lambda: defaultdict(list))
    for row in records:
        by_profile[row["profile"]][row["case"]].append(row)
    lines = ["| Profile | Verified SAT trials | Verified UNSAT trials | Other trials | Suite PAR-2 (s) |",
             "| --- | ---: | ---: | --- | ---: |"]
    scores = {profile: {} for profile in by_profile}
    for profile, cases in by_profile.items():
        counts = Counter((r["event"], r["status"]) for rows in cases.values() for r in rows)
        other = Counter(r["event"] for rows in cases.values() for r in rows if r["event"] != "SOLVED")
        score = sum(median(r["par2_seconds"] for r in rows) for rows in cases.values())
        for name, rows in cases.items():
            solved = [r for r in rows if r["event"] == "SOLVED"]
            scores[profile][name] = (
                median(r["par2_seconds"] for r in rows),
                median(r["solver_seconds"] + r["checker_seconds"] for r in solved) if solved else None,
                len(solved), len(rows))
        lines.append(f"| {profile} | {counts['SOLVED', 'SAT']} | {counts['SOLVED', 'UNSAT']} | "
                     f"{', '.join(f'{k}={v}' for k, v in sorted(other.items())) or '—'} | {score:.6f} |")
    profiles = sorted(scores)
    external = {"kissat", "cadical-full", "cms-default", "cms-parity", "abc"} & scores.keys()
    subject = next((p for p in ("adaptive-structured-gated", "candidate") if p in scores), None)
    factors = ["vs Kissat", "vs fastest external"] if subject and external else []
    lines.extend(["", "Cells show median PAR-2 / median verified solver-plus-checker milliseconds "
                  "(verified trials / total). Factors use verified paired totals.", "",
                  "| Case | " + " | ".join(profiles + factors) + " |",
                  "| --- |" + " ---: |" * (len(profiles) + len(factors))])
    for name in sorted({name for cases in scores.values() for name in cases}):
        totals = {}
        cells = []
        for profile in profiles:
            data = scores[profile].get(name)
            if data:
                par, total, solved, count = data
                totals[profile] = total
                verification = f"{total * 1000:.3f}" if total is not None else "—"
                cells.append(f"{par * 1000:.3f} / {verification} ({solved}/{count})")
            else:
                cells.append("—")
        if factors:
            eligible = [totals[p] for p in external if totals.get(p) is not None]
            denominator = totals.get(subject)
            cells.extend(f"{comparison / denominator:.2f}×" if comparison and denominator else "—"
                         for comparison in (totals.get("kissat"), min(eligible, default=None)))
        lines.append("| " + " | ".join([name, *cells]) + " |")
    (out / "summary.md").write_text("\n".join(lines) + "\n")


def run(args):
    manifest = args.manifest.resolve()
    lock = json.loads(manifest.read_text())
    check_inputs(manifest, lock)
    current, dependencies = artifacts(args.candidate.resolve())
    ablations = {name: artifacts(Path(path).resolve())[0] for name, path in args.ablation}
    baseline = args.baseline.resolve()
    need(sha256(baseline) == BASE_SHA256, "binary does not match the performance plan baseline")
    frozen = {**current, "candidate": {"path": str(baseline), "sha256": BASE_SHA256, "source": BASE}}
    profiles = lock["profiles"]
    schedule = [(case, tag, repeat) for case in lock["cases"] for tag in case.get("profiles", profiles)
                for repeat in range(case["repeats"])]
    random.Random(lock["order_seed"]).shuffle(schedule)
    limits = dict(lock["limits"], cpu=args.cpu, memory_bytes=MEMORY, file_bytes=1024**3,
                  extended_checker=True, cake_heap_mib=3072, cake_stack_mib=256)
    need(args.cpu in os.sched_getaffinity(0), "CPU outside the available affinity")
    need(len(schedule) * limits["solver_wall_seconds"] <= lock["core_seconds"], "schedule exceeds solver budget")
    out = args.output.resolve()
    out.mkdir(parents=True)
    dump(out / "run.json", dict(manifest_sha256=sha256(manifest), host=environment(args.cpu),
                               schedule=lock, limits=limits, artifacts=current, baseline=frozen["candidate"],
                               ablations={name: info["candidate"] for name, info in ablations.items()},
                               pins=dependencies["pins"]))
    timeout = limits["solver_wall_seconds"]
    rows = []
    print(f"{len(schedule)} planned trials, {lock['core_seconds']} solver core-seconds maximum", flush=True)
    with (out / "runs.jsonl").open("x", buffering=1) as stream:
        for number, (case, tag, repeat) in enumerate(schedule, 1):
            profile = profiles[tag]
            tools = current
            if profile.get("baseline"):
                tools = frozen
            elif "ablation" in profile:
                tools = ablations[profile["ablation"]]
            source = manifest.parent / case["files"]["source"]["path"]
            folder = out / f"{number:04}"
            if lock["format"] == "cnf":
                result = run_case(profile["backend"], tools, source, folder, limits,
                                  expected=case.get("status"), **profile.get("options", {}))
            else:
                if profile["backend"] == "polynomial":
                    target = manifest.parent / case["files"]["miter"]["path"]
                    result = polynomial_trial(source, target, case["width"], folder, limits)
                else:
                    result = circuit_trial(profile["backend"], {"source": source.name, "query": case["query"]},
                                           tools, source.parent, folder, args.cpu, solver_limit=timeout,
                                           **profile.get("options", {}))
                if result["event"] == "SOLVED" and result["status"] != case.get("status"):
                    result["event"] = "WRONG_ANSWER"
            row = compact(result, tag, case, repeat, timeout)
            rows.append(row)
            stream.write(json.dumps({**result, **row, "folder": folder.name}) + "\n")
            if result["event"] not in ("SOLVED", "TIMEOUT"):
                print(case["id"], tag, result["event"], str(folder), flush=True)
            if number % 50 == 0:
                print(f"{number}/{len(schedule)} trials recorded", flush=True)
    report(out, rows)
    return int(any(r["event"] not in ("SOLVED", "TIMEOUT") for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze-analogue")
    freeze.add_argument("manifest", type=Path)
    freeze.add_argument("output", type=Path)
    trial = sub.add_parser("run")
    trial.add_argument("manifest", type=Path)
    trial.add_argument("output", type=Path)
    trial.add_argument("--baseline", type=Path, required=True)
    trial.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    trial.add_argument("--ablation", nargs=2, action="append", default=[], metavar=("NAME", "PATH"))
    trial.add_argument("--cpu", type=int, required=True)
    args = parser.parse_args()
    if args.command == "run":
        return run(args)
    need(args.manifest.resolve().parent == args.output.resolve().parent, "preserve the original input paths")
    cases = analogue(args.manifest)
    profiles = {name: {"backend": name, "baseline": name == BASE_PROFILES[0]} for name in BASE_PROFILES}
    dump(args.output, dict(format="cnf", order_seed=ORDER_SEED, cases=cases, profiles=profiles,
                           limits={"solver_wall_seconds": 30, "checker_wall_seconds": 180},
                           core_seconds=30 * len(profiles) * sum(c["repeats"] for c in cases)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
