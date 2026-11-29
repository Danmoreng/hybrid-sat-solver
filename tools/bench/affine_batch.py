"""Compare affine kernels and scoped reuse with independently checked batch jobs."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys

from generate import encode
from process import execute
from profiles import failure_kind, read_log
from run import ROOT, artifacts, environment, need, sha256
from search_reduction import dump
from validate.model import read_status


MODES = (("prior", "sparse"), ("sparse", "sparse"), ("adaptive", "auto"), ("session", "session"))
TIMINGS = re.compile(r"^c batch item=(\d+) exit=(\d+) seconds=(\S+)$", re.M)


def instance(spec):
    rng = random.Random(spec["seed"])
    n = spec["variables"]
    values = {v: rng.randrange(2) for v in range(1, n + 1)}
    rows = []
    for variable in range(spec["nullity"] + 1, n + 1):
        pins = [variable, *rng.sample(range(1, variable), min(spec["width"] - 1, variable - 1))]
        rows.append((pins, sum(values[pin] for pin in pins) % 2))
    original = list(rows)
    for _ in range(spec["redundant_rows"]):
        (a, ar), (b, br) = rng.sample(original, 2)
        rows.append((sorted(set(a) ^ set(b)), ar ^ br))
    jobs = []
    for item in range(spec["jobs"]):
        contradicted = item % 3 == 1
        pins = rng.choice(original)[0] if contradicted else rng.sample(range(1, n + 1), 4)
        scope = [v if values[v] else -v for v in pins]
        if contradicted:
            scope[0] *= -1
        jobs.append(dict(scope=scope, status="UNSAT" if contradicted else "SAT"))
    return encode(n, [], rows), jobs


def prepare(design, output):
    cases = []
    inputs = output / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    for spec in design["cases"]:
        source, jobs = instance(spec)
        target = inputs / (spec["name"] + ".xnf")
        if target.exists():
            need(target.read_text() == source, "frozen affine input changed")
        else:
            target.write_text(source)
        cases.append(dict(name=spec["name"], file=target.name, sha256=sha256(target), jobs=jobs))
    path = output / "cases.json"
    if path.exists():
        need(json.loads(path.read_text()) == cases, "frozen affine scopes changed")
    else:
        dump(path, cases)
    return cases


def write_csv(path, rows):
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(args):
    design = json.loads(args.design.read_text())
    cases = prepare(design, args.output)
    if args.candidate is None:
        print(f"Frozen {len(cases)} affine inputs with their assumption scopes")
        return
    need(args.prior is not None, "scoring requires the frozen prior executable")
    need(not (args.output / "runs").exists(), "batch scoring requires a fresh runs directory")
    candidate = args.candidate.resolve()
    tools, pins = artifacts(candidate)
    limits = design["limits"]
    freeze = dict(design_sha256=sha256(args.design), cases_sha256=sha256(args.output / "cases.json"),
                  source=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                  prior_sha256=sha256(args.prior), candidate_sha256=sha256(candidate),
                  flags_sha256=sha256(candidate.with_name("compile_commands.json")),
                  cadical=pins["pins"]["cadical"]["commit"], host=environment(limits["cpu"]),
                  limits=limits, modes=MODES)
    dump(args.output / "freeze.json", freeze)
    bound = (limits["memory_bytes"], limits["cpu"])
    options = dict(file_bytes=limits["file_bytes"])
    proof_checker = tools["component_checker"]["path"]
    cake = tools["cake_xlrup"]["path"]
    trials, jobs = [], []
    for index, case in enumerate(cases):
        source = args.output / "inputs" / case["file"]
        need(case["sha256"] == sha256(source), "affine input changed")
        for repeat in range(design["repetitions"]):
            offset = (index + repeat) % len(MODES)
            for position, (label, mode) in enumerate(MODES[offset:] + MODES[:offset]):
                directory = args.output / "runs" / case["name"] / label / str(repeat)
                directory.mkdir(parents=True)
                manifest, answers = directory / "jobs.tsv", directory / "answers"
                base = [str(source), "--native-xor", f"--affine-decision={mode}", "--proof-format=auto-binary", "--timing"]
                manifest.write_text("".join("\t".join([*base, *(arg for lit in job["scope"]
                    for arg in ("--assume", str(lit)))]) + "\n" for job in case["jobs"]))
                exe = args.prior.resolve() if label == "prior" else candidate
                batch = execute([exe, "--batch", manifest, answers], directory, "batch", limits["batch_seconds"], *bound, **options)
                log = read_log(directory, batch["stdout"])
                error = failure_kind(batch, log, read_log(directory, batch["stderr"]))
                timings = {int(item): float(seconds) for item, _, seconds in TIMINGS.findall(log)}
                verified = 0
                checker_seconds = 0.0
                for item, job in enumerate(case["jobs"], 1):
                    answer = answers / str(item)
                    model, proof = answer / "solver.stdout", answer / "proof"
                    status = "UNKNOWN"
                    if model.exists():
                        try:
                            status = read_status(model.read_text().splitlines())
                        except ValueError:
                            if not error:
                                raise
                    event = error or "WRONG_STATUS"
                    wall = None
                    if status == job["status"]:
                        material = ["--witness", model] if status == "SAT" else ["--proof", proof]
                        checked = execute([sys.executable, proof_checker, source, "--native-xor", "--cake", cake,
                                           *material, *(f"--assume={lit}" for lit in job["scope"])], answer, "checker",
                                          limits["checker_seconds"], *bound, **options)
                        wall = checked["wall_seconds"]
                        checker_seconds += wall
                        lines = read_log(answer, checked["stdout"]).splitlines()
                        good = not checked["timed_out"] and checked["exit_code"] == 0 and lines == [f"s VERIFIED {status}"]
                        event = "SOLVED" if good else "CHECKER_FAILED"
                        verified += good
                    stderr = answer / "solver.stderr"
                    metrics = re.search(r"^c xor_stats (.*)$", stderr.read_text(), re.M) if stderr.exists() else None
                    data = dict(pair.split("=") for pair in metrics[1].split()) if metrics else {}
                    jobs.append(dict(case=case["name"], variant=label, repeat=repeat, item=item, event=event, status=status,
                                     solver_s=timings.get(item), checker_s=wall, proof_bytes=proof.stat().st_size if proof.exists() else 0,
                                     **{key: data.get(key) for key in ("affine_kernel", "affine_work", "affine_provenance_work",
                                                                      "affine_base_rows_loaded", "affine_base_rows_reused")}))
                trials.append(dict(case=case["name"], variant=label, repeat=repeat, position=position,
                                   event=error or ("SOLVED" if verified == len(case["jobs"]) else "UNVERIFIED"),
                                   verified=verified, scheduled=len(case["jobs"]), solver_s=batch["wall_seconds"],
                                   checker_s=checker_seconds, checked_s=batch["wall_seconds"] + checker_seconds,
                                   solver_rss_kib=batch["peak_rss_kib"]))
                print(case["name"], label, repeat, f"{verified}/{len(case['jobs'])}", flush=True)
    write_csv(args.output / "trials.csv", trials)
    write_csv(args.output / "query-results.csv", jobs)
    grouped = defaultdict(list)
    for trial in trials:
        grouped[trial["case"], trial["variant"]].append(trial)
    dump(args.output / "summary.json", [dict(case=case, variant=variant, verified=sum(row["verified"] for row in rows),
        median_solver_s=median(row["solver_s"] for row in rows), median_checked_s=median(row["checked_s"] for row in rows))
        for (case, variant), rows in sorted(grouped.items())])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("design", type=Path)
    cli.add_argument("output", type=lambda value: Path(value).resolve())
    cli.add_argument("--prior", type=Path)
    cli.add_argument("--candidate", type=Path)
    run(cli.parse_args())
