"""Prepare and run the pinned SAT Competition development or confirmation split."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime, timezone
from hashlib import sha256 as digest
import json
import lzma
import math
import os
from pathlib import Path
import re
import subprocess
import sys

from holdout import DEPS, ROOT, capture, download, manifest, row, sha256, write_json
from profiles import CONFIGS
from report import report

LOCK = ROOT / "benchmarks/public2026.json"
MIB = 1024**2


def corpus(cache):
    lock = json.loads(LOCK.read_text())
    cache.mkdir(parents=True, exist_ok=True)
    uri_list = cache / "track_main_2026.uri"
    download(lock["uri_list"], uri_list, lock["uri_list_sha256"], MIB)
    urls = [line.strip().replace("http:", "https:", 1) for line in uri_list.read_text().splitlines() if line.strip()]
    if lock["schema"] != 1 or len(urls) != lock["source_count"]:
        raise ValueError("invalid public corpus inventory")
    splits = lock["splits"]
    if set(splits) != {"development", "confirmation"} or not all(splits.values()):
        raise ValueError("public corpus requires two nonempty splits")
    all_cases = [case for cases in splits.values() for case in cases]
    pilot = json.loads((ROOT / "benchmarks/sat2026.json").read_text())["sample"]
    for field in ("key", "cnf_sha256"):
        values = {case[field] for case in all_cases}
        if len(values) != len(all_cases) or values & {case[field] for case in pilot}:
            raise ValueError(f"public corpus contains a duplicate or pilot {field}")
    if {case["family"] for case in splits["development"]} & {case["family"] for case in splits["confirmation"]}:
        raise ValueError("public corpus splits share a source family")
    for case in all_cases:
        position, key = case["position"], case["key"]
        if (not re.fullmatch(r"[a-f0-9]{32}", key) or not 1 <= position <= len(urls)
                or case["url"] != urls[position - 1] or not case["url"].endswith("/" + key)):
            raise ValueError("public corpus URL mismatch")
        if not 0 < case["bytes"] <= 64 * MIB or not 0 < case["cnf_bytes"] <= 1536 * MIB:
            raise ValueError("public corpus input exceeds the declared inventory bounds")
    return splits


def prepare(split, destination, cache):
    cases = corpus(cache.parent)[split]
    cache.mkdir(parents=True, exist_ok=True)
    destination.mkdir(parents=True)
    commit = capture(["git", "rev-parse", "HEAD"])
    instances = []
    for case in cases:
        name = f"public2026-{case['position']:03d}-{case['key'][:8]}"
        archive = cache / (case["key"] + ".download")
        download(case["url"], archive, case["sha256"], case["bytes"])
        cnf = destination / f"{name}.cnf"
        hashed = digest()
        size = 0
        with lzma.open(archive, "rb") as compressed, cnf.open("wb") as extracted:
            for block in iter(lambda: compressed.read(MIB), b""):
                size += len(block)
                if size > case["cnf_bytes"]:
                    raise ValueError(f"expanded size exceeds pin for {name}")
                hashed.update(block)
                extracted.write(block)
        if size != case["cnf_bytes"] or hashed.hexdigest() != case["cnf_sha256"]:
            raise ValueError(f"incorrect expanded hash or size for {name}")
        provenance = destination / f"{name}.source.json"
        write_json(provenance, case)
        item = row(destination, name, case["family"], cnf, provenance, case, commit,
                   pins={"source_url": case["url"]})
        item["split"] = split
        instances.append(item)
    manifest(destination, f"public-{split}", instances)
    print(f"Prepared {len(instances)} {split} inputs in {destination}", flush=True)


def physical_core(cpu):
    topology = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
    return tuple((topology / name).read_text().strip() for name in ("physical_package_id", "core_id"))


def run(split, args):
    suite = f"public-{split}"
    input_file = args.manifest.resolve(strict=True)
    original = json.loads(input_file.read_text())
    pinned = {case["cnf_sha256"] for case in corpus(args.cache.resolve().parent)[split]}
    rows = original["instances"]
    actual = {item["sha256"] for item in rows}
    if actual != pinned or len(rows) != len(pinned) or any(item["split"] != split for item in rows):
        raise ValueError("public manifest differs from the pinned split")
    cpus = args.cpus
    if (not cpus or not set(cpus) <= os.sched_getaffinity(0)
            or len({physical_core(cpu) for cpu in cpus}) != len(cpus)
            or len(cpus) > len(rows)):
        raise ValueError("supply one logical CPU per distinct available physical core")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        raise ValueError("invalid solver timeout")
    profiles = CONFIGS[args.config]
    per_instance = len(profiles) * math.ceil(args.timeout)
    worst = per_instance * len(rows)
    if args.core_seconds < worst:
        raise ValueError(f"requires {worst} solver core-seconds, budget {args.core_seconds}")
    target = args.output.resolve()
    target.mkdir(parents=True)
    started = datetime.now(timezone.utc).isoformat()
    shards = []
    for index, cpu in enumerate(cpus):
        cases = rows[index::len(cpus)]
        worker = target / f"cpu-{cpu}"
        shard_manifest = target / f"cpu-{cpu}-manifest.json"
        slice_manifest = []
        for item in cases:
            paths = {key: str((input_file.parent / item[key]).resolve())
                     for key in ("path", "original_source_path")}
            slice_manifest.append({**item, **paths})
        write_json(shard_manifest, {**original, "instances": slice_manifest})
        argv = [sys.executable, str(ROOT / "tools/bench/run.py"), "--suite", suite, "--config", args.config,
                "--manifest", str(shard_manifest), "--output", str(worker), "--cpu", str(cpu),
                "--timeout", str(args.timeout), "--checker-timeout", str(args.checker_timeout),
                "--file-mib", str(args.file_mib), "--core-seconds", str(len(cases) * per_instance),
                "--order-seed", str(args.order_seed + index), "--candidate", str(args.candidate.resolve())]
        shards.append((worker, argv))
    write_json(target / "schedule.json", {"lock_sha256": sha256(LOCK), "manifest_sha256": sha256(input_file),
                                          "started_utc": started, "split": split, "workers": shards_as_json(shards),
                                          "config": args.config, "profiles": profiles,
                                          "solver_budget_core_seconds": args.core_seconds,
                                          "worst_case_solver_core_seconds": worst})
    print(f"{len(rows) * len(profiles)} trials, {len(cpus)} independent workers, bound {worst} core-seconds",
          flush=True)

    def worker_run(shard):
        directory, argv = shard
        with (target / f"{directory.name}.log").open("w") as output:
            return subprocess.run(argv, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT).returncode

    with ThreadPoolExecutor(max_workers=len(cpus)) as workers:
        codes = list(workers.map(worker_run, shards))
    if any(code not in (0, 1) for code in codes):
        raise RuntimeError(f"at least one worker failed to run the full shard: {codes}")
    before = None
    combined = []
    with (target / "runs.jsonl").open("x") as raw:
        for directory, _ in shards:
            metadata = json.loads((directory / "run.json").read_text())
            snapshot = json.loads((directory / "instances.json").read_text())
            identity = (metadata["artifacts"], metadata["profiles"], metadata["dependency_build"], metadata["source"])
            if before is not None and identity != before:
                raise ValueError("baseline artifacts or source changed between workers")
            before = identity
            for item in snapshot["instances"]:
                combined.append({**item, **{key: f"{directory.name}/{item[key]}"
                                            for key in ("path", "original_source_path")}})
            for line in (directory / "runs.jsonl").read_text().splitlines():
                trial = json.loads(line)
                trial["cpu"] = metadata["limits"]["cpu"]
                trial["log_directory"] = f"{directory.name}/{trial['log_directory']}"
                trial["run_id"] = target.name
                raw.write(json.dumps(trial) + "\n")
    write_json(target / "instances.json", {**original, "instances": combined})
    write_json(target / "run.json", {
        **metadata, "run_id": target.name, "started_utc": started,
        "limits": {**metadata["limits"], "cpu": cpus},
        "solver_budget_core_seconds": args.core_seconds, "worst_case_solver_core_seconds": worst,
        "separate_checker_upper_bound_seconds": len(rows) * len(profiles) * args.checker_timeout,
        "input_manifest_sha256": sha256(target / "instances.json"), "worker_exit_codes": codes,
        "workers": [name.name for name, _ in shards], "environment": [worker_environment(path) for path, _ in shards],
    })
    with (target / "report.md").open("w") as summary, redirect_stdout(summary):
        report(target)
    print(f"Summary at {target / 'report.md'}, worker statuses {codes}", flush=True)
    return int(any(codes))


def shards_as_json(shards):
    return [{"worker": str(path), "argv": argv} for path, argv in shards]


def worker_environment(path):
    return json.loads((path / "run.json").read_text())["environment"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "run"))
    cli.add_argument("split", choices=("development", "confirmation"))
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--cache", type=Path, default=DEPS / "sat2026/public30")
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--config", choices=("public-cnf", "public-structured"), default="public-cnf")
    cli.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    cli.add_argument("--cpus", type=int, nargs="+", default=[min(os.sched_getaffinity(0))])
    cli.add_argument("--timeout", type=float, default=30)
    cli.add_argument("--checker-timeout", type=float, default=180)
    cli.add_argument("--file-mib", type=int, default=1024)
    cli.add_argument("--core-seconds", type=int)
    cli.add_argument("--order-seed", type=int, default=642019)
    args = cli.parse_args()
    if args.action == "prepare":
        prepare(args.split, args.output.resolve(), args.cache.resolve())
        return 0
    if args.manifest is None or args.core_seconds is None:
        cli.error("run needs --manifest and an explicit --core-seconds")
    return run(args.split, args)


if __name__ == "__main__":
    sys.exit(main())
