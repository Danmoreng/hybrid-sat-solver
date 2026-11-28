"""Prepare and compare solver revisions on the locked 24-case competition corpus."""
import argparse
from collections import Counter
import csv
import gzip
import os
import json
import lzma
from pathlib import Path
import random
import shlex
import shutil
from tempfile import TemporaryDirectory

from frobenius import FILE, MEMORY, record
from performance import compact, safe_path
from performance_public import heldout_archive
from profiles import run_case
from public_corpus import physical_core
from run import ROOT, artifacts, need, sha256

LOCK = ROOT / "benchmarks/performance/m20-confirmation.json"
RESERVED = ROOT / "benchmarks/performance/public-reserved.json"


def prepare(output):
    lock = json.loads(LOCK.read_text())
    reservations = {f"public-{row['position']:03d}": row for row in json.loads(RESERVED.read_text())["cases"]}
    archives = output / "archives"
    archives.mkdir(parents=True, exist_ok=True)
    for case in lock["cases"]:
        original = reservations[case["id"]]
        need(original["url"] == case["source"] and original["bytes"] == case["archive_bytes"],
             f"archive metadata differs for {case['id']}")
        packed = heldout_archive(original, archives)
        need(sha256(packed) == case["files"]["archive"]["sha256"], f"archive changed for {case['id']}")
        target = output / case["files"]["source"]["path"]
        expected = case["files"]["source"]["sha256"]
        if not target.is_file() or sha256(target) != expected:
            partial = target.with_suffix(".part")
            with lzma.open(packed, "rb") as source, partial.open("wb") as sink:
                shutil.copyfileobj(source, sink, 1024 * 1024)
            need(partial.stat().st_size == case["cnf_bytes"] and sha256(partial) == expected,
                 f"decoded input changed for {case['id']}")
            partial.replace(target)
        print(f"verified {case['id']}", flush=True)


def capture(profile, tools, source, output, limits, flags, scratch):
    with TemporaryDirectory(prefix="post-release-case-", dir=scratch) as temporary:
        staging = Path(temporary) / "run"
        row = run_case(profile, tools, source, staging, limits, extra_flags=flags)
        for log in staging.glob("*.std*"):
            shutil.copy2(log, output / log.name)
        proof = row["proof"]
        if proof and proof["bytes"] and row["validation"]["status"] == "VERIFIED":
            target = output / (proof["path"] + ".gz")
            partial = target.with_suffix(".tmp")
            with (staging / proof["path"]).open("rb") as original, gzip.open(partial, "wb", compresslevel=1) as zipped:
                shutil.copyfileobj(original, zipped, 1024 * 1024)
            partial.replace(target)
            proof["archive"] = {"path": target.name, "sha256": sha256(target)}
        return row


def compare(args):
    lock = json.loads(LOCK.read_text())
    cases = lock["cases"]
    need(len(cases) == len({case["id"] for case in cases}) == 24, "expected the 24 original locked cases")
    need(lock["limits"] == {"solver_wall_seconds": 300, "checker_wall_seconds": 300}, "original caps changed")
    need(0 <= args.shard < args.shards <= len(cases), "invalid shard assignment")
    need(args.cpu in os.sched_getaffinity(0), "requested CPU unavailable")
    args.output.mkdir(parents=True, exist_ok=True)
    binaries = {"release": args.baseline.resolve(), "candidate": args.candidate.resolve()}
    flags = {"release": shlex.split(args.baseline_flags), "candidate": shlex.split(args.candidate_flags)}
    tools, _ = artifacts(binaries["candidate"])
    schedule = list(cases)
    random.Random(lock["order_seed"]).shuffle(schedule)
    selected = schedule[args.shard::args.shards]
    settings = dict(manifest_sha256=sha256(LOCK), cases=[case["id"] for case in selected],
                    runners={name: {"path": str(binary), "sha256": sha256(binary), "flags": flags[name]}
                             for name, binary in binaries.items()},
                    cpu=args.cpu, core=physical_core(args.cpu), shard=args.shard, shards=args.shards,
                    limits=dict(lock["limits"], cpu=args.cpu, memory_bytes=MEMORY, file_bytes=FILE,
                                extended_checker=True, cake_heap_mib=3072, cake_stack_mib=256),
                    proof_profile="adaptive-structured-gated", runner_sha256=sha256(Path(__file__)),
                    checkers={name: tool for name, tool in tools.items() if "checker" in name
                              or name in {"drat-trim", "cake_xlrup"}})
    config = args.output / "run.json"
    if config.exists():
        need(json.loads(config.read_text()) == json.loads(json.dumps(settings)), "shard settings changed")
    else:
        record(config, settings)
    rows = []
    for index, case in enumerate(selected):
        pinned = case["files"]["source"]
        source = safe_path(args.inputs.resolve(), pinned["path"])
        need(sha256(source) == pinned["sha256"], f"input changed for {case['id']}")
        order = list(binaries)
        if (index + args.shard) % 2:
            order.reverse()
        for name in order:
            output = args.output / case["id"] / name
            output.mkdir(parents=True, exist_ok=True)
            summary = output / "trial.json"
            if summary.exists():
                row = json.loads(summary.read_text())
            else:
                selected_tools = dict(tools, candidate=settings["runners"][name])
                row = capture(settings["proof_profile"], selected_tools, source, output, settings["limits"],
                              flags[name], args.scratch)
                record(summary, row)
            result = compact(row, name, case, 0, lock["limits"]["solver_wall_seconds"])
            result["input_sha256"] = pinned["sha256"]
            result["binary_sha256"] = settings["runners"][name]["sha256"]
            result["cpu"] = args.cpu
            result["rss_kib"] = row["process"]["peak_rss_kib"]
            result["checker_event"] = row["validation"]["detail"]
            result["total_seconds"] = (result["solver_seconds"] + result["checker_seconds"]
                                       if result["checker_seconds"] is not None else None)
            rows.append(result)
            print(case["id"], name, result["event"], result["checker_event"], result["solver_seconds"], flush=True)
        result_pair = [row for row in rows[-2:] if row["event"] == "SOLVED"]
        need(len({row["status"] for row in result_pair}) <= 1, f"verified answers disagree for {case['id']}")
    record(args.output / "results.json", rows)


def export(output, shards):
    entries = json.loads(LOCK.read_text())["cases"]
    pins = {case["id"]: case["files"]["source"]["sha256"] for case in entries}
    expected = {(case, profile) for case in pins for profile in ("release", "candidate")}
    rows = []
    configs = [json.loads((shard / "run.json").read_text()) for shard in shards]
    need(len({tuple(config["core"]) for config in configs}) == len(configs),
         "shards must use distinct physical cores")
    need(all(config["manifest_sha256"] == sha256(LOCK) for config in configs), "a shard used a different lock")
    need(all(config["runners"] == configs[0]["runners"] for config in configs), "shard variants differ")
    for config, shard in zip(configs, shards, strict=True):
        for row in json.loads((shard / "results.json").read_text()):
            key = (row["case"], row["profile"])
            need(key in expected and row["case"] in config["cases"] and row["input_sha256"] == pins[row["case"]],
                 f"unexpected or duplicate trial {key}")
            need(row["binary_sha256"] == config["runners"][row["profile"]]["sha256"],
                 f"incorrect solver binary for {key}")
            expected.remove(key)
            rows.append(row)
    need(not expected, "missing competition trial results")
    rows.sort(key=lambda row: (row["case"], row["profile"]))
    with output.open("w") as target:
        writer = csv.DictWriter(target, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for profile in ("release", "candidate"):
        scores = [row for row in rows if row["profile"] == profile]
        print(profile, dict(Counter(row["event"] for row in scores)),
              f"PAR-2 sum {sum(row['par2_seconds'] for row in scores):.3f} s")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action", required=True)
    setup = actions.add_parser("prepare")
    setup.add_argument("output", type=Path)
    measure = actions.add_parser("run")
    measure.add_argument("inputs", type=Path)
    measure.add_argument("output", type=Path)
    measure.add_argument("--baseline", type=Path, required=True)
    measure.add_argument("--candidate", type=Path, required=True)
    measure.add_argument("--baseline-flags", default="--frobenius=ryzen")
    measure.add_argument("--candidate-flags", required=True)
    measure.add_argument("--cpu", type=int, required=True)
    measure.add_argument("--shard", type=int, required=True, help="zero-based shard index")
    measure.add_argument("--shards", type=int, required=True)
    measure.add_argument("--scratch", type=Path, default=Path("/dev/shm"))
    collect = actions.add_parser("export")
    collect.add_argument("output", type=Path)
    collect.add_argument("shards", type=Path, nargs="+")
    args = cli.parse_args()
    if args.action == "prepare":
        prepare(args.output.resolve())
    elif args.action == "run":
        compare(args)
    else:
        export(args.output, args.shards)


if __name__ == "__main__":
    main()
