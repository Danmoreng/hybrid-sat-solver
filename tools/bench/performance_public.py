"""Run the post-M12 public pilot and the separately frozen 300-second confirmation."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256 as new_hash
import json
import lzma
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen

from performance import BASE_PROFILES, BASE_SHA256, ORDER_SEED, check_inputs, dump, report
from public_corpus import physical_core
from run import ROOT, artifacts, load_suite, need, sha256


DIRECTORY = ROOT / "benchmarks/performance"
RESERVED = DIRECTORY / "public-reserved.json"
FROZEN = {"backend": BASE_PROFILES[0], "baseline": True}
SELECTORS = {selector: {"backend": BASE_PROFILES[0], "options": {"extra_flags": [f"--progress={selector}"]}}
             for selector in ("always", "bounded")}


def prepare_pilot(source, out):
    metadata = load_suite("public-development", source, False)
    out.mkdir(parents=True)
    inputs = out / "inputs"
    inputs.mkdir()
    cases = []
    for row in metadata["instances"]:
        path = inputs / (row["instance_id"] + ".cnf")
        shutil.copyfile(source.parent / row["path"], path)
        cases.append(dict(id=row["instance_id"], family=row["source_family"], repeats=1,
                          files={"source": {"path": str(path.relative_to(out)), "sha256": row["sha256"]}}))
    profiles = {"frozen": FROZEN, **SELECTORS}
    lock = dict(format="cnf", order_seed=ORDER_SEED + 20, cases=cases, profiles=profiles,
                limits={"solver_wall_seconds": 60, "checker_wall_seconds": 180},
                core_seconds=60 * len(cases) * len(profiles))
    dump(out / "manifest.json", lock)
    check_inputs(out / "manifest.json", lock)


def prepare_regression(source, out, selector):
    source_lock = DIRECTORY / "baseline.json"
    old = json.loads(source_lock.read_text())
    check_inputs(source / "instances.json", old)
    out.mkdir(parents=True)
    cases = []
    for case in old["cases"]:
        path = case["files"]["source"]["path"]
        target = out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / path, target)
        repeats = 3 if case["id"] == "24-sha4-planted" else 11
        cases.append({**case, "repeats": repeats})
    profiles = {"frozen": FROZEN, "candidate": SELECTORS[selector]}
    profiles.update((name, {"backend": name}) for name in BASE_PROFILES[1:])
    limits = old["limits"]
    lock = dict(format="cnf", order_seed=ORDER_SEED + 201, cases=cases, profiles=profiles, limits=limits,
                core_seconds=limits["solver_wall_seconds"] * len(profiles) * sum(c["repeats"] for c in cases))
    dump(out / "manifest.json", lock)


def heldout_archive(row, folder):
    path = folder / f"{row['position']}.xz"
    if not (path.is_file() and path.stat().st_size == row["bytes"]):
        partial = path.with_suffix(".part")
        with urlopen(row["url"], timeout=60) as response, partial.open("wb") as out:
            size = 0
            for block in iter(lambda: response.read(256 * 1024), b""):
                size += len(block)
                need(size <= row["bytes"], f"archive larger than catalog for position {row['position']}")
                out.write(block)
        need(size == row["bytes"], f"archive length changed for position {row['position']}")
        partial.replace(path)
    return path


def earlier_ids_and_hashes():
    base = ROOT / "benchmarks"
    older = json.loads((base / "public2026.json").read_text())["splits"]
    rows = [case for group in older.values() for case in group]
    rows += json.loads((base / "sat2026.json").read_text())["sample"]
    rows += json.loads((base / "structure-public.json").read_text())["cases"]
    return {r["position"] for r in rows}, {r["cnf_sha256"] for r in rows}


def freeze_release(pilot, output, candidate):
    metadata = json.loads((pilot / "run.json").read_text())
    tools, _ = artifacts(candidate.resolve())
    candidate_sha = tools["candidate"]["sha256"]
    need(metadata["artifacts"]["candidate"]["sha256"] == candidate_sha, "pilot used a different candidate binary")
    need(metadata["manifest_sha256"] == sha256(DIRECTORY / "m20-pilot.json"), "pilot schedule identity changed")
    raw = pilot / "runs.jsonl"
    trials = [json.loads(line) for line in raw.read_text().splitlines()]
    counts = {}
    for profile in ("frozen", *SELECTORS):
        group = [r for r in trials if r["profile"] == profile]
        need(len(group) == len({r["case"] for r in group}) == 24, f"incomplete pilot profile {profile}")
        counts[profile] = {"verified": sum(r["event"] == "SOLVED" for r in group),
                           "par2_seconds": sum(r["par2_seconds"] for r in group)}
    a, b = (counts[name] for name in ("always", "bounded"))
    close = abs(a["par2_seconds"] - b["par2_seconds"]) < .01 * min(a["par2_seconds"], b["par2_seconds"])
    ordered = max(SELECTORS, key=lambda tag: (counts[tag]["verified"], -counts[tag]["par2_seconds"]))
    selected = "bounded" if a["verified"] == b["verified"] and close else ordered
    profiles = {"candidate": SELECTORS[selected], "frozen": FROZEN}
    profiles.update((name, {"backend": name}) for name in BASE_PROFILES[1:])
    external = ("kissat", "cadical", "cryptominisat", "drat-trim", "cake_xlrup")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dump(output, dict(selected=selected, candidate_sha256=candidate_sha, baseline_sha256=BASE_SHA256,
                      source_commit=commit, reservation_sha256=sha256(RESERVED),
                      pilot_manifest_sha256=metadata["manifest_sha256"], pilot_trial_sha256=sha256(raw),
                      pilot_counts=counts, profiles=profiles,
                      external_artifacts={name: tools[name]["sha256"] for name in external}))
    print(f"Frozen {selected} from the 72-trial pilot at {candidate_sha}", flush=True)


def prepare_confirmation(freeze, out, candidate):
    freeze = freeze.resolve()
    candidate = candidate.resolve()
    relative = freeze.relative_to(ROOT)
    committed = subprocess.check_output(["git", "show", f"HEAD:{relative.as_posix()}"], cwd=ROOT)
    need(committed == freeze.read_bytes(), "the release freeze must be committed before opening the held-out inputs")
    config = json.loads(committed)
    tools, _ = artifacts(candidate)
    need(config["candidate_sha256"] == tools["candidate"]["sha256"], "the confirmation binary differs from the freeze")
    need(config["baseline_sha256"] == BASE_SHA256 and config["reservation_sha256"] == sha256(RESERVED),
         "baseline or reserved catalog changed")
    need(all(tools[name]["sha256"] == digest for name, digest in config["external_artifacts"].items()),
         "an external comparison artifact differs from the freeze")
    reservation = json.loads(RESERVED.read_text())
    reserved = reservation["cases"]
    positions, older_hashes = earlier_ids_and_hashes()
    new_positions = {r["position"] for r in reserved}
    need(len(reserved) == len(new_positions) == 24 and not (positions & new_positions),
         "previously measured input listed in the confirmation registration")
    profiles = config["profiles"]
    need(set(profiles) == {"candidate", "frozen", "kissat", "cadical-full", "cms-default", "cms-parity"},
         "confirmation must use the six locked profiles")
    out.mkdir(parents=True, exist_ok=True)
    archives = out / "archives"
    archives.mkdir(exist_ok=True)
    cases = []
    for row in reserved:
        archive = heldout_archive(row, archives)
        target = out / f"public-{row['position']:03d}.cnf"
        partial = target.with_suffix(".part")
        identity = new_hash()
        size = 0
        with lzma.open(archive, "rb") as packed, partial.open("wb") as decoded:
            for block in iter(lambda: packed.read(1024 * 1024), b""):
                size += len(block)
                need(size <= 768 * 1024**2, f"decoded CNF exceeds the bound at position {row['position']}")
                decoded.write(block)
                identity.update(block)
        digest = identity.hexdigest()
        need(digest not in older_hashes, f"previously used or duplicate decoded CNF at {row['position']}")
        older_hashes.add(digest)
        partial.replace(target)
        files = {"source": {"path": target.name, "sha256": digest},
                 "archive": {"path": str(archive.relative_to(out)), "sha256": sha256(archive)}}
        cases.append(dict(id=f"public-{row['position']:03d}", family=row["family"], repeats=1, files=files,
                          source=row["url"], archive_bytes=row["bytes"], cnf_bytes=size))
        print(f"locked {cases[-1]['id']} {cases[-1]['family']}", flush=True)
    limits = {"solver_wall_seconds": reservation["solver_wall_seconds"],
              "checker_wall_seconds": reservation["checker_wall_seconds"]}
    budget = reservation["base_solver_core_seconds"] + reservation["extra_cms_gauss_core_seconds"]
    need(len(profiles) * len(cases) * limits["solver_wall_seconds"] == budget, "confirmation solver budget changed")
    lock = dict(format="cnf", order_seed=ORDER_SEED + 200, cases=cases, profiles=profiles,
                limits=limits, core_seconds=budget, release_freeze_sha256=sha256(freeze),
                frozen_binary=config["candidate_sha256"])
    dump(out / "manifest.json", lock)


def run(args):
    manifest = args.manifest.resolve()
    root = manifest.parent
    data = json.loads(manifest.read_text())
    if expected := data.get("frozen_binary"):
        need(sha256(args.candidate) == expected, "candidate differs from the confirmation freeze")
        pinned = subprocess.check_output(["git", "show", "HEAD:benchmarks/performance/m20-confirmation.json"], cwd=ROOT)
        need(pinned == manifest.read_bytes(), "commit the exact held-out input hashes before running")
    check_inputs(manifest, data)
    cpus = args.cpus
    need(len({physical_core(cpu) for cpu in cpus}) == len(cpus) and len(cpus) <= len(data["cases"]),
         "each shard needs a different physical core")
    dependencies = {int(cpu): Path(report_path).resolve() for cpu, report_path in args.after}
    need(len(dependencies) == len(args.after) and set(dependencies) <= set(cpus),
         "dependency markers must name distinct scheduled CPUs")
    out = args.output.resolve()
    out.mkdir(parents=True)
    paths = []
    jobs = []
    for index, cpu in enumerate(cpus):
        subset = data["cases"][index::len(cpus)]
        core = data["limits"]["solver_wall_seconds"] * sum(
            c["repeats"] * len(c.get("profiles", data["profiles"])) for c in subset)
        lock = {**data, "cases": subset, "order_seed": data["order_seed"] + index, "core_seconds": core}
        shard = root / f"{out.name}-cpu-{cpu}.json"
        dump(shard, lock)
        dest = out / f"cpu-{cpu}"
        argv = [sys.executable, str(ROOT / "tools/bench/performance.py"), "run", str(shard), str(dest),
                "--baseline", str(args.baseline.resolve()), "--candidate", str(args.candidate.resolve()), "--cpu", str(cpu)]
        paths.append(dest)
        marker = dependencies.get(cpu)
        jobs.append(dict(cpu=cpu, core_seconds=core, manifest_sha256=sha256(shard), argv=argv,
                         after=str(marker) if marker else None))
    need(sum(job["core_seconds"] for job in jobs) == data["core_seconds"], "shard budgets do not match the lock")
    dump(out / "schedule.json", dict(manifest_sha256=sha256(manifest), jobs=jobs, lock=data))
    print(f"{len(data['cases'])} instances on {len(jobs)} physical cores, up to {data['core_seconds']} solver core-seconds",
          flush=True)

    def worker(job):
        with (out / f"cpu-{job['cpu']}.log").open("w") as log:
            if job["after"]:
                marker = Path(job["after"])
                deadline = time.monotonic() + 1800
                print(f"waiting for {marker}", file=log, flush=True)
                while not marker.is_file():
                    if time.monotonic() >= deadline:
                        print("separate measurement did not finish", file=log, flush=True)
                        return 2
                    time.sleep(1)
            return subprocess.run(job["argv"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode

    with ThreadPoolExecutor(max_workers=len(jobs)) as executor:
        codes = list(executor.map(worker, jobs))
    need(all(code in (0, 1) for code in codes), f"at least one shard failed: {codes}")
    summaries = []
    trials = []
    with (out / "runs.jsonl").open("x") as log:
        for path in paths:
            summary = json.loads((path / "run.json").read_text())
            summaries.append(summary)
            with (path / "runs.jsonl").open() as raw:
                for line in raw:
                    trial = json.loads(line)
                    trial["folder"] = f"{path.name}/{trial['folder']}"
                    trial["cpu"] = summary["limits"]["cpu"]
                    trials.append({key: trial[key] for key in ("case", "family", "profile", "repeat", "status", "event",
                                                              "solver_seconds", "checker_seconds", "proof_bytes",
                                                              "par2_seconds", "cpu")})
                    log.write(json.dumps(trial) + "\n")
    tools = summaries[0]["artifacts"]
    need(all(summary["artifacts"] == tools for summary in summaries), "artifact identity changed between shards")
    expected = {(c["id"], p, rep) for c in data["cases"] for p in c.get("profiles", data["profiles"])
                for rep in range(c["repeats"])}
    need(len(expected) == len(trials) and expected == {(t["case"], t["profile"], t["repeat"]) for t in trials},
         "incomplete or duplicate paired results")
    outcomes = {}
    for trial in trials:
        if trial["event"] == "SOLVED":
            need(outcomes.setdefault(trial["case"], trial["status"]) == trial["status"],
                 f"verified status mismatch for {trial['case']}")
    dump(out / "run.json", dict(manifest_sha256=sha256(manifest), artifacts=tools, shard_exit_codes=codes,
                               hosts=[s["host"] for s in summaries], trial_count=len(trials), **data))
    report(out, trials)
    print(f"{len(trials)} recorded trials, shard exits {codes}", flush=True)
    return int(any(codes))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    pilot = sub.add_parser("prepare-pilot")
    pilot.add_argument("source", type=Path)
    pilot.add_argument("output", type=Path)
    confirmation = sub.add_parser("prepare-confirmation")
    confirmation.add_argument("freeze", type=Path)
    confirmation.add_argument("output", type=Path)
    regression = sub.add_parser("prepare-regression")
    regression.add_argument("source", type=Path)
    regression.add_argument("output", type=Path)
    regression.add_argument("--selector", choices=tuple(SELECTORS), required=True)
    freeze = sub.add_parser("freeze-release")
    freeze.add_argument("pilot", type=Path)
    freeze.add_argument("output", type=Path)
    evaluation = sub.add_parser("run")
    evaluation.add_argument("manifest", type=Path)
    evaluation.add_argument("output", type=Path)
    evaluation.add_argument("--baseline", type=Path, required=True)
    evaluation.add_argument("--cpus", nargs="+", type=int, required=True)
    evaluation.add_argument("--after", nargs=2, action="append", default=[], metavar=("CPU", "SUMMARY"),
                            help="start this shard after a separate run writes the given summary file")
    for parser in (confirmation, evaluation, freeze):
        parser.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    args = cli.parse_args()
    if args.command == "prepare-pilot":
        prepare_pilot(args.source.resolve(), args.output.resolve())
    elif args.command == "prepare-confirmation":
        prepare_confirmation(args.freeze, args.output.resolve(), args.candidate)
    elif args.command == "prepare-regression":
        prepare_regression(args.source.resolve(), args.output.resolve(), args.selector)
    elif args.command == "freeze-release":
        freeze_release(args.pilot.resolve(), args.output.resolve(), args.candidate)
    else:
        return run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
