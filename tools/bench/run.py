"""Run a frozen, certified baseline comparison on one logical CPU."""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import random
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import DEPS, LOCK, ROOT, capture, sha256, verify_source
from process import LOG_AND_PROOF_LIMIT_BYTES
from record_candidate_build import INPUTS as CANDIDATE_INPUTS
from profiles import CONFIGS, PARITY, read_log, run_case

SCREENING_CORE_SECONDS = 15 * 60
PUBLIC_TIMEOUTS = {"public-development": 300, "public-confirmation": 5000}
SUITE_CONFIGS = {"smoke": "baselines", "smoke-native": "native",
                 "gauss": "gauss", "gauss-native": "gauss",
                 "xor": "xor", "xor-native": "xor-native",
                 "components": "components", "components-native": "components-native",
                 "separator": "separator", "separator-native": "separator",
                 "component-cache": "component-cache", "component-cache-native": "component-cache",
                 "frontier": "frontier", "frontier-native": "frontier",
                 "symmetry": "symmetry",
                 "abstraction": "abstraction", "abstraction-native": "abstraction",
                 "algebraic-branching": "algebraic-branching", "algebraic-branching-native": "algebraic-branching",
                 "local-search": "local-search",
                 "local-search-gate": "local-search-gate",
                 "cube-and-conquer": "cube-and-conquer",
                 "failed-literal": "failed-literal",
                 "policy": "policy", "policy-native": "policy-native",
                 "proof-policy": "proof-policy", "proof-policy-native": "proof-policy-native",
                 "pivot": "pivot", "pivot-native": "pivot-native",
                 "xor-split": "xor-split", "xor-split-native": "xor-split-native",
                 "analogue30": "frozen-cnf", "analogue30-native": "frozen-native",
                 "sat2026": "frozen-cnf",
                 **dict.fromkeys(PUBLIC_TIMEOUTS, "public-cnf")}
GAUSS_CALLS = re.compile(r"^c \[g (\d+)\]\s+elim called\s*:\s*([0-9]+)", re.M)
GAUSS_MATRIX = re.compile(r"^c \[matrix\] Good\s+matrix\s+(\d+)\s+(\d+) x\s+(\d+)", re.M)


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def artifacts(candidate):
    path = DEPS / "build.json"
    need(path.is_file(), "baselines unavailable: run tools/build_deps.py")
    recorded = json.loads(path.read_text())
    need(recorded["lock_sha256"] == sha256(LOCK), "dependency lock changed since building")
    for name, pin in recorded["pins"].items():
        verify_source(DEPS / "src" / name, pin["commit"])
    tools = recorded["artifacts"]
    for name, metadata in tools.items():
        path = ROOT / metadata["path"]
        need(path.is_file(), f"baseline artifact unavailable: {path}")
        need(sha256(path) == metadata["sha256"], f"baseline artifact changed: {path}")
        metadata["path"] = str(path)

    need(candidate.is_file() and os.access(candidate, os.X_OK), f"candidate unavailable: {candidate}")
    build_record = candidate.with_name("candidate-build.json")
    need(build_record.is_file(), "candidate build record unavailable: run cmake --build --preset release")
    candidate_build = json.loads(build_record.read_text())
    need(candidate_build["build_type"] == "Release", "comparison requires a release candidate")
    need(candidate_build["source_files"] == {name: sha256(ROOT / name) for name in CANDIDATE_INPUTS},
         "candidate source files changed since building")
    need(candidate_build["cadical_library_sha256"] == tools["cadical_release_library"]["sha256"],
         "candidate does not use the recorded release CaDiCaL library")
    need(candidate_build["binary_sha256"] == sha256(candidate), "candidate binary changed since building")
    tools["candidate"] = {"path": str(candidate), "sha256": candidate_build["binary_sha256"],
                          "build": candidate_build}
    crypto = candidate_build["openssl_library"]
    need(sha256(Path(crypto["path"])) == crypto["sha256"], "OpenSSL library changed since candidate build")
    for name, filename in (("model_checker", "model.py"), ("xor_checker", "xor_certificate.py"),
                           ("component_checker", "component.py")):
        checker = ROOT / "tools/validate" / filename
        tools[name] = {"path": str(checker), "sha256": sha256(checker), "interpreter": sys.executable,
                       "interpreter_sha256": sha256(Path(sys.executable))}
    tools["xor_checker"]["cake_xlrup"] = tools["cake_xlrup"]
    tools["component_checker"]["cake_xlrup"] = tools["cake_xlrup"]
    tools["component_checker"]["drat-trim"] = tools["drat-trim"]
    share_checker = candidate.with_name("share-proof-check")
    if share_checker.is_file():
        tools["share_checker"] = {"path": str(share_checker), "sha256": sha256(share_checker)}
    return tools, recorded


def load_suite(suite, manifest, native):
    metadata = json.loads(manifest.read_text())
    regime = "native_xor_file_end_to_end" if native else "identical_cnf_end_to_end"
    need(metadata["suite"] == suite and metadata["timing_regime"] == regime,
         "suite name or timing regime does not match the selected configuration")
    need(metadata["exact_tweet_reproduction"] is False, "exact tweet reproduction has no original inputs")
    needed = {"instance_id", "path", "sha256", "source_family", "format", "semantic_parameters",
              "split", "encoding_commit", "original_source_path", "original_source_sha256"}
    instances = metadata["instances"]
    need(isinstance(instances, list) and bool(instances), "suite has no instances")
    seen = set()
    for instance in instances:
        need(needed <= instance.keys(), "incomplete instance metadata")
        name = instance["instance_id"]
        need(re.fullmatch(r"[a-zA-Z0-9_-]+", name) and name not in seen, f"invalid or duplicate instance ID: {name}")
        seen.add(name)
        need(instance["format"] == ("xnf" if native else "cnf"), f"incompatible format for {name}")
        for field, hash_field in (("path", "sha256"), ("original_source_path", "original_source_sha256")):
            path = manifest.parent / instance[field]
            need(path.is_file(), f"unresolved {field} for {name}")
            need(sha256(path) == instance[hash_field], f"invalid {hash_field} for {name}")
        need(instance.get("expected_status") in (None, "SAT", "UNSAT"), f"invalid expected status for {name}")
    return metadata


def snapshot_inputs(manifest, suite, output):
    inputs = output / "inputs"
    inputs.mkdir()
    for row in suite["instances"]:
        for field, digest, extension in (("path", "sha256", row["format"]),
                                         ("original_source_path", "original_source_sha256", "source.json")):
            target = inputs / f"{row[digest]}.{extension}"
            if not target.exists():
                shutil.copyfile(manifest.parent / row[field], target)
            need(sha256(target) == row[digest], f"{field} changed after preflight")
            row[field] = str(target.relative_to(output))
    (output / "instances.json").write_text(json.dumps(suite, indent=2) + "\n")


def environment(cpu):
    root = Path(f"/sys/devices/system/cpu/cpu{cpu}")
    cpuinfo = Path("/proc/cpuinfo").read_text()
    meminfo = Path("/proc/meminfo").read_text().splitlines()[0]
    cgroup = Path("/proc/self/cgroup").read_text().strip()
    path = Path("/sys/fs/cgroup") / cgroup.partition("::/")[2]

    def read(name):
        return name.read_text().strip() if name.is_file() else None

    return {
        "kernel": platform.platform(), "os_release": read(Path("/etc/os-release")),
        "cpu": re.search(r"^model name\s*:\s*(.*)$", cpuinfo, re.M)[1],
        "memory": meminfo, "affinity": sorted(os.sched_getaffinity(0)), "selected_cpu": cpu,
        "selected_core_id": read(root / "topology/core_id"),
        "smt_siblings": read(root / "topology/thread_siblings_list"),
        "frequency_governor": read(root / "cpufreq/scaling_governor"),
        "frequency_min_khz": read(root / "cpufreq/scaling_min_freq"),
        "frequency_max_khz": read(root / "cpufreq/scaling_max_freq"),
        "perf_event_paranoid": read(Path("/proc/sys/kernel/perf_event_paranoid")),
        "cgroup": cgroup, "cgroup_cpu_max": read(path / "cpu.max"),
        "cgroup_memory_max": read(path / "memory.max"), "python": sys.version,
        "benchexec": shutil.which("benchexec"),
        "isolation": "process group, affinity, per-process RLIMIT_AS/CPU/FSIZE, pidfd wall timeout",
        "resource_metrics": "Linux wait4 for solver/checker leader, includes children reaped by the leader",
        "sibling_exclusive": False,
    }


def source_identity(tools, candidate):
    head = capture(["git", "rev-parse", "HEAD"])
    files = sorted(set(capture(["git", "ls-files", "-c", "-o", "--exclude-standard", "-z"]).split("\0")))
    flags = candidate.parent / "compile_commands.json"
    tools["candidate"].update(source_commit=head, compile_commands_sha256=sha256(flags) if flags.is_file() else None)
    for checker in ("model_checker", "xor_checker", "component_checker"):
        tools[checker]["source_commit"] = head
    return {"commit": head, "working_tree": capture(["git", "status", "--porcelain"]),
            "files": {name: sha256(ROOT / name) for name in files if name and (ROOT / name).is_file()}}


def diagnostic_counters(directory):
    output = read_log(directory, "solver.stdout")
    calls = {}
    for matrix, count in GAUSS_CALLS.findall(output):
        calls[matrix] = max(calls.get(matrix, 0), int(count))
    return {"elimination_calls": sum(calls.values()),
            "matrix_dimensions": [[int(rows), int(cols)] for _, rows, cols in GAUSS_MATRIX.findall(output)]}


def run(args):
    native = args.suite.endswith("-native")
    diagnostic = args.config == "gauss"
    choices = {SUITE_CONFIGS[args.suite]}
    if args.suite in PUBLIC_TIMEOUTS:
        choices.add("public-structured")
    if args.suite == "public-development":
        choices.update(("proof-policy", "proof-encoding-public"))
    elif args.suite in {"component-cache", "component-cache-native"}:
        choices.add("component-cache-normalized")
        if not native:
            choices.add("component-conditioning")
    elif args.suite in {"pivot", "pivot-native"}:
        choices.add(args.suite.replace("pivot", "pivot-index"))
        choices.add(args.suite.replace("pivot", "proof-encoding"))
    if args.suite in {"pivot", "pivot-native", "xor-split", "xor-split-native"}:
        choices.add("structured-native" if native else "structured")
    need(args.config in choices, "configuration is incompatible with suite")
    need(args.cpu in os.sched_getaffinity(0), "selected CPU is outside allowed affinity")
    need(not diagnostic or args.repetitions == 1, "a capability diagnostic needs exactly one repetition")
    extended = args.suite in PUBLIC_TIMEOUTS
    max_timeout = PUBLIC_TIMEOUTS.get(args.suite, 5 if args.suite == "sat2026" else 2)
    need(args.repetitions > 0 and math.isfinite(args.timeout) and 0 < args.timeout <= max_timeout,
         f"runs require positive repetitions and at most {max_timeout} seconds per solver invocation")
    profiles = (("cms-native" if native else "cms-parity"),) if diagnostic else CONFIGS[args.config]
    manifest = (args.manifest or ROOT / f"build/benchmarks/{args.suite}.json").resolve()
    suite = load_suite(args.suite, manifest, native)
    worst = args.repetitions * len(suite["instances"]) * len(profiles) * math.ceil(args.timeout)
    budget = args.core_seconds
    if extended:
        need(budget is not None, "public evaluation requires an explicit --core-seconds budget")
        need(all(row["split"] == args.suite.removeprefix("public-") for row in suite["instances"]),
             "manifest mixes development and confirmation inputs")
    else:
        budget = SCREENING_CORE_SECONDS if budget is None else budget
        need(budget <= SCREENING_CORE_SECONDS, "screening budget cannot exceed 900 core-seconds")
    need(0 < budget and worst <= budget,
         f"solver budget exceeded: up to {worst} core-seconds, budget {budget}")
    need(math.isfinite(args.checker_timeout) and 0 < args.checker_timeout <= (3600 if extended else 60),
         "checker timeout outside the suite limit")
    need(0 < args.file_mib <= (4096 if extended else 128), "file limit outside the suite limit")
    schedule = [(repeat, index, profile) for repeat in range(1, args.repetitions + 1)
                for index in range(len(suite["instances"])) for profile in profiles]
    random.Random(args.order_seed).shuffle(schedule)
    candidate = args.candidate.resolve()
    tools, build = artifacts(candidate)
    source = source_identity(tools, candidate)
    output = args.output.resolve()
    limits = {"solver_wall_seconds": args.timeout, "checker_wall_seconds": args.checker_timeout,
              "memory_bytes": 8 * 1024**3, "file_bytes": args.file_mib * 1024**2, "cpu": args.cpu}
    if extended:
        limits.update(extended_checker=True, cake_heap_mib=3072, cake_stack_mib=256)
    output.mkdir(parents=True)
    snapshot_inputs(manifest, suite, output)
    compile_commands = candidate.parent / "compile_commands.json"
    if compile_commands.is_file():
        shutil.copyfile(compile_commands, output / "candidate-compile-commands.json")
    build_logs = output / "build-logs"
    shutil.copytree(DEPS / "logs", build_logs)
    cms_compile = DEPS / "src/cryptominisat/build/compile_commands.json"
    shutil.copyfile(cms_compile, build_logs / "cms-compile-commands.json")
    (output / "run.json").write_text(json.dumps({
        "run_id": output.name, "started_utc": datetime.now(timezone.utc).isoformat(),
        "command": [sys.executable, *sys.argv], "working_directory": str(Path.cwd()),
        "suite": args.suite, "profiles": profiles, "repetitions": args.repetitions, "order_seed": args.order_seed,
        "timing_regime": suite["timing_regime"], "diagnostic_only": diagnostic,
        "proof_mode": "certified, binary DRAT, binary XLRUP input-bound hybrid text XLRUP, or scoped component bundles",
        "solver_defaults_seed": 0, "parity_flags": PARITY, "limits": limits,
        "environment": environment(args.cpu), "source": source,
        "artifacts": tools, "dependency_build": build,
        "build_logs": {path.name: sha256(path) for path in sorted(build_logs.iterdir()) if path.is_file()},
        "solver_budget_core_seconds": budget, "worst_case_solver_core_seconds": worst,
        "separate_checker_upper_bound_seconds": len(schedule) * limits["checker_wall_seconds"],
        "input_manifest_sha256": sha256(output / "instances.json"),
    }, indent=2) + "\n")
    print(f"{len(schedule)} trials, solver budget at most {worst} core-seconds. Output {output}", flush=True)
    failures = 0
    verified_answers = {}
    with (output / "runs.jsonl").open("x", buffering=1) as raw:
        for number, (repeat, index, profile) in enumerate(schedule, 1):
            instance = suite["instances"][index]
            directory = output / "cases" / f"{number:04}"
            answer = run_case(profile, tools, output / instance["path"], directory, limits, native,
                              diagnostic, instance.get("expected_status"))
            if diagnostic:
                answer["gauss"] = diagnostic_counters(directory)
                if answer["gauss"]["elimination_calls"] == 0 and answer["event"] == "SOLVED":
                    answer["event"] = "GAUSS_INACTIVE"
            answer.update(run_id=output.name, repetition=repeat, ordinal=number, instance=instance["instance_id"],
                          input_sha256=instance["sha256"], source_family=instance["source_family"],
                          log_directory=str(directory.relative_to(output)), timing_regime=suite["timing_regime"])
            raw.write(json.dumps(answer, allow_nan=False) + "\n")
            if answer["event"] not in {"SOLVED", "TIMEOUT", "INCONCLUSIVE"} or (
                    diagnostic and answer["event"] != "SOLVED"):
                failures += 1
                print(f"{profile} / {instance['instance_id']} · {answer['event']} · {directory}", flush=True)
            if answer["event"] == "SOLVED":
                previous = verified_answers.setdefault(instance["instance_id"], answer["status"])
                if previous != answer["status"]:
                    failures += 1
                    print(f"Conflicting verified answers for {instance['instance_id']} · {directory}", flush=True)
    print(f"Finished {len(schedule)} trials with {failures} failures.", flush=True)
    return int(failures > 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True, choices=SUITE_CONFIGS)
    parser.add_argument("--config", required=True, choices=(*CONFIGS, "gauss"))
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=2.0)
    parser.add_argument("--core-seconds", type=int)
    parser.add_argument("--checker-timeout", type=float, default=60.0)
    parser.add_argument("--file-mib", type=int, default=LOG_AND_PROOF_LIMIT_BYTES // 1024**2)
    parser.add_argument("--order-seed", type=int, default=291140)
    try:
        sys.exit(run(parser.parse_args()))
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        parser.exit(2, f"{error}\n")
