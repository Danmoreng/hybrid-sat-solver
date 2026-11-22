"""Freeze and execute the local M12 evaluation with separate timing regimes."""
import argparse
from collections import defaultdict
from contextlib import redirect_stdout
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys

from holdout import DEPS, ROOT, capture, materialize_analogue, materialize_official, sha256, write_json
from process import execute
from report import report
from run import artifacts, environment
from profiles import CONFIGS

PLAN = ROOT / "benchmarks/final_plan.json"
CANDIDATE = ROOT / "build/release/hybrid-sat"
MATERIALS = {
    "analogue": "analogue/analogue30.json", "sat2026": "official/sat2026.json",
    "native": "analogue/analogue30-native.json", "circuits": "analogue/circuit-holdout.json",
}
SOURCES = ("benchmarks/analogue30.json", "benchmarks/sat2026.json", "benchmarks/final_plan.json",
           "src", "tools/bench", "tools/validate", "CMakeLists.txt", "CMakePresets.json")


def check_source(plan):
    result = subprocess.run(["git", "diff", "--quiet", plan["solver_commit"], "--",
                             "src", "CMakeLists.txt", "CMakePresets.json"], cwd=ROOT)
    if result.returncode != 0:
        raise ValueError("candidate source differs from the frozen solver commit")


def source_files():
    files = capture(["git", "ls-files", "-c", "-o", "--exclude-standard", "-z", "--", *SOURCES])
    return {name: sha256(ROOT / name) for name in sorted(set(files.split("\0")) - {""})
            if (ROOT / name).is_file()}


def kernel_build(output, m4ri):
    include = m4ri / "usr/include"
    library = m4ri / "usr/lib/x86_64-linux-gnu/libm4ri.a"
    exe = output / "gf2-compare"
    compiler = shutil.which("g++")
    if compiler is None or not library.is_file() or not (include / "m4ri/m4ri.h").is_file():
        raise ValueError("M4RI archives unavailable. See docs/m12-reproduce.md.")
    argv = [compiler, "-std=c++20", "-O3", "-DNDEBUG", "-Isrc", "-isystem", str(include),
            "-Wall", "-Wextra", "-Wpedantic", "tools/bench/gf2.cpp", "src/algebra/xor.cpp",
            str(library), "-o", str(exe)]
    subprocess.run(argv, cwd=ROOT, check=True)
    return {"path": str(exe), "sha256": sha256(exe), "argv": argv, "m4ri_library": str(library),
            "m4ri_library_sha256": sha256(library), "compiler_sha256": sha256(Path(compiler))}


def freeze(args):
    if args.cpu not in os.sched_getaffinity(0):
        raise ValueError("selected CPU is outside available affinity")
    plan = json.loads(PLAN.read_text())
    check_source(plan)
    tools, dependencies = artifacts(CANDIDATE)
    output = args.output.resolve()
    output.mkdir(parents=True)
    inputs = output / "materialized"
    materialize_analogue(inputs / "analogue", CANDIDATE, plan["solver_commit"])
    materialize_official(inputs / "official", args.official_cache.resolve(), plan["solver_commit"])
    kernel = kernel_build(output, args.m4ri.resolve())
    files = {lane: {"path": "materialized/" + path, "sha256": sha256(inputs / path)}
             for lane, path in MATERIALS.items()}
    write_json(output / "freeze.json", {
        "schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(), "plan": plan,
        "plan_sha256": sha256(PLAN), "source_files": source_files(), "inputs": files,
        "candidate_compile_commands_sha256": sha256(CANDIDATE.with_name("compile_commands.json")),
        "compiler_version": capture(["g++", "--version"]), "environment": environment(args.cpu),
        "dependencies": dependencies, "tools": tools, "kernel": kernel,
        "profiles": {name: CONFIGS[name] for name in ("frozen-cnf", "frozen-native")},
        "scoring": "verified solver wall time, twice the timeout for every other outcome; median across repetitions",
    })
    print(f"Frozen input and build manifest at {output / 'freeze.json'}", flush=True)


def kernel_run(kernel, config, output, cpu):
    output.mkdir()
    result = execute([kernel["path"], "--holdout"], output, "kernel", config["timeout"], 8 * 1024**3, cpu)
    write_json(output / "run.json", {"timing_regime": "fresh_state_library_kernel",
                                   "build": kernel, "process": result, "cpu": cpu, "budget": config})
    if result["timed_out"] or result["exit_code"] != 0:
        return 1
    groups = defaultdict(list)
    with (output / "kernel.stdout").open(newline="") as log:
        for row in csv.DictReader(log):
            key = tuple(row[title] for title in ("rows", "columns", "generation_density_pct",
                                                "seed", "rank", "inconsistent"))
            groups[key].append((float(row["packed_us"]), float(row["m4ri_us"])))
    if len(groups) != 4 or any(len(rows) != config["repetitions"] for rows in groups.values()):
        raise ValueError("incomplete GF(2) kernel run")
    lines = ["# Fresh-state GF(2) kernel", "", "Five 210 ms batches per engine and matrix. Times in μs.",
             "M4RI times include a fresh matrix copy. Packed elimination also tracks row provenance.", "",
             "| Rows | Columns | Density % | Seed | Rank | Inconsistent | Packed median | M4RI median |",
             "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for key, samples in groups.items():
        packed, m4ri = map(median, zip(*samples, strict=True))
        lines.append("| " + " | ".join((*key, f"{packed:.3f}", f"{m4ri:.3f}")) + " |")
    (output / "report.md").write_text("\n".join(lines) + "\n")
    return 0


def run(args):
    folder = args.output.resolve()
    frozen = json.loads((folder / "freeze.json").read_text())
    plan, cpu = frozen["plan"], frozen["environment"]["selected_cpu"]
    check_source(plan)
    if cpu != args.cpu or frozen["plan_sha256"] != sha256(PLAN) or frozen["source_files"] != source_files():
        raise ValueError("source, plan or CPU changed after freezing")
    tools, _ = artifacts(CANDIDATE)
    if tools != frozen["tools"] or sha256(CANDIDATE.with_name("compile_commands.json")) != frozen["candidate_compile_commands_sha256"]:
        raise ValueError("candidate or baseline artifacts changed after freezing")
    kernel = frozen["kernel"]
    if sha256(Path(kernel["path"])) != kernel["sha256"]:
        raise ValueError("kernel executable changed after freezing")
    inputs = {lane: folder / info["path"] for lane, info in frozen["inputs"].items()}
    if any(sha256(path) != frozen["inputs"][lane]["sha256"] for lane, path in inputs.items()):
        raise ValueError("input manifest changed after freezing")

    outputs = {}
    for lane in ("analogue", "native", "circuits", "kernel", "sat2026"):
        output = folder / lane
        config = plan[lane]
        if lane == "kernel":
            outputs[lane] = kernel_run(kernel, config, output, cpu)
            continue
        if lane == "circuits":
            command = ["tools/bench/circuit_run.py"]
        else:
            command = ["tools/bench/run.py", "--order-seed", str(plan["order_seed"])]
            for name in ("suite", "config", "timeout"):
                command.extend([f"--{name}", str(config[name])])
        argv = [sys.executable, *command, "--manifest", str(inputs[lane]), "--output", str(output),
                "--cpu", str(cpu), "--repetitions", str(config["repetitions"]),
                "--core-seconds", str(config["core_seconds"])]
        outputs[lane] = subprocess.run(argv, cwd=ROOT).returncode
        if lane != "circuits" and (output / "runs.jsonl").exists():
            with (output / "report.md").open("w", encoding="utf-8") as stream:
                with redirect_stdout(stream):
                    report(output)
    write_json(folder / "execution.json", outputs)
    return int(any(outputs.values()))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("freeze", "run"))
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    cli.add_argument("--official-cache", type=Path, default=DEPS / "sat2026")
    cli.add_argument("--m4ri", type=Path, default=DEPS / "m4ri/root")
    args = cli.parse_args()
    if args.action == "freeze":
        freeze(args)
        return 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
