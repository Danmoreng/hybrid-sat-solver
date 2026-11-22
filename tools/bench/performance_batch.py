"""Compare isolated verified CLI calls with independently verified in-process batches."""
import argparse
import csv
import json
from pathlib import Path
import random
from statistics import median

from performance import BASE, BASE_SHA256, MEMORY, check_inputs, dump
from process import execute
from profiles import checker_result, read_log, solver_argv
from run import ROOT, artifacts, environment, need, run_case, sha256
from validate.model import read_status


PROFILE = "adaptive-structured-gated"


def individual(tools, root, cases, output, limits):
    rows = []
    for index, case in enumerate(cases, 1):
        source = root / case["files"]["source"]["path"]
        raw = run_case(PROFILE, tools, source, output / str(index), limits, expected=case.get("status"))
        rows.append({**raw, "case": case["id"]})
    return sum(r["process"]["wall_seconds"] for r in rows), rows


def batch(tools, root, cases, output, limits):
    request = output / "jobs.tsv"
    folders = output / "jobs"
    manifest = []
    for case in cases:
        source = root / case["files"]["source"]["path"]
        flags = solver_argv(PROFILE, tools, source, "reserved-proof-name")[1:-3]
        manifest.append("\t".join([str(source), *flags]))
    request.write_text("\n".join(manifest) + "\n")
    argv = [tools["candidate"]["path"], "--batch", request, folders]
    process = execute(argv, output, "batch", limits["solver_wall_seconds"], limits["memory_bytes"],
                      limits["cpu"], file_bytes=limits["file_bytes"])
    dump(output / "process.json", process)
    need(process["exit_code"] == 0 and not process["timed_out"], f"batch failed, see {output}")
    rows = []
    for index, case in enumerate(cases, 1):
        directory = folders / str(index)
        source = root / case["files"]["source"]["path"]
        proof = directory / "proof"
        status = read_status(read_log(directory, "solver.stdout").splitlines())
        if status not in ("SAT", "UNSAT") or case.get("status") not in (None, status):
            rows.append(dict(case=case["id"], status=status, event="WRONG_ANSWER"))
            continue
        check = checker_result(status, "component", tools, source, proof, directory, limits, False)
        rows.append(dict(case=case["id"], status=status, validation=check,
                         proof_bytes=proof.stat().st_size if proof.is_file() else None,
                         event="SOLVED" if check["status"] == "VERIFIED" else "VALIDATION_FAILURE"))
    return process["wall_seconds"], rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--baseline", type=Path, required=True)
    cli.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    cli.add_argument("--cpu", type=int, required=True)
    args = cli.parse_args()
    manifest = args.manifest.resolve()
    locked = json.loads(manifest.read_text())
    check_inputs(manifest, locked)
    limits = dict(locked["limits"], cpu=args.cpu, memory_bytes=MEMORY, file_bytes=1024**3,
                  extended_checker=True, cake_heap_mib=3072, cake_stack_mib=256)
    current, pins = artifacts(args.candidate.resolve())
    base = args.baseline.resolve()
    need(sha256(base) == BASE_SHA256, "incorrect performance plan baseline")
    frozen = {**current, "candidate": {"path": str(base), "sha256": BASE_SHA256, "source": BASE}}
    cases = locked["cases"]
    modes = ("frozen", "individual", "batch")
    repetitions = locked["repetitions"]
    schedule = [(mode, repeat) for mode in modes for repeat in range(repetitions)]
    rng = random.Random(locked["order_seed"])
    orders = [rng.sample(cases, len(cases)) for _ in range(repetitions)]
    rng.shuffle(schedule)
    need(locked["core_seconds"] == (2 * len(cases) + 1) * repetitions * limits["solver_wall_seconds"],
         "batch schedule solver budget changed")
    out = args.output.resolve()
    out.mkdir(parents=True)
    dump(out / "run.json", dict(manifest=locked, manifest_sha256=sha256(manifest), limits=limits,
                               host=environment(args.cpu), artifacts=current, pins=pins["pins"],
                               baseline=frozen["candidate"]))
    records, answers = [], {}
    print(f"{len(schedule)} groups of {len(cases)} instances on CPU {args.cpu}", flush=True)
    with (out / "groups.jsonl").open("x", buffering=1) as log:
        for mode, repeat in schedule:
            output = out / f"{mode}-{repeat:02}"
            output.mkdir()
            tool = frozen if mode == "frozen" else current
            work = batch if mode == "batch" else individual
            elapsed, rows = work(tool, manifest.parent, orders[repeat], output, limits)
            completed = [r for r in rows if r["event"] == "SOLVED"]
            for row in completed:
                need(answers.setdefault(row["case"], row["status"]) == row["status"],
                     f"profile disagreement on {row['case']}")
            checked = sum(r["validation"]["process"]["wall_seconds"] for r in completed)
            record = dict(mode=mode, repeat=repeat, trials=len(rows), verified=len(completed),
                          solver_seconds=elapsed, checker_seconds=checked, total_seconds=elapsed + checked)
            if len(rows) != len(completed):
                print(f"{mode} group {repeat} has an unverified trial, see {output}", flush=True)
            records.append(record)
            log.write(json.dumps({**record, "rows": rows}) + "\n")
    with (out / "groups.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(stream, records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    for mode in modes:
        rows = [r for r in records if r["mode"] == mode]
        solve, total = (median(r[key] for r in rows) for key in ("solver_seconds", "total_seconds"))
        print(f"{mode}: {sum(r['verified'] for r in rows)} verified, median solver {solve:.6f} s, "
              f"median full {total:.6f} s")
    return int(any(r["trials"] != r["verified"] for r in records))


if __name__ == "__main__":
    raise SystemExit(main())
