"""Compare algebraic pipelines on fixed native ANF queries."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import random
import re
import shutil
from statistics import median
import sys
import tarfile
import tempfile
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from anf_cases import samples
from build_deps import DEPS, ROOT, capture, sha256
from process import execute
from profiles import failure_kind, read_log
from run import artifacts, environment, source_identity
from validate.model import read_status

# The original-input checker is also a standalone command.
sys.path.insert(0, str(ROOT / "tools/validate"))
from anf import read_anf, satisfies

CONFIGS = {"m6": {"cdcl": ("off", "off"), "gf2": ("off", "root"),
                  "gf2-trail": ("off", "trail"), "elimlin": ("elimlin", "root"),
                  "bosphorus": None}}
CONFIGS["m6-confirm"] = CONFIGS["m6"]
GB_BASE = ["--gb", "1", "--gbwholevars", "0", "--gbmaxvars", "12", "--gbwindow", "16",
           "--gbsplit", "0", "--gbsteps", "512", "--gbmaxcells", "536870912", "--el", "0", "--xl", "0"]
CONFIGS["m7"] = {
    "elimlin": ("elimlin", "root"), "xl2": ("xl2", "root"), "xl3": ("xl3", "root"),
    "gb-graded": ("gb-graded", "root"), "gb-lex": ("gb-lex", "root"),
    "bosphorus-local-lex": [*GB_BASE, "--gbfull", "0", "--gbdeg", "3"],
    "bosphorus-local-f4": [*GB_BASE, "--gbfull", "1", "--gbengine", "1"],
}
CONFIGS["factor"] = {mode: (mode, "pivot") for mode in ("off", "elimlin", "xl3", "factor")}
CONFIGS["cones"] = {"off": ("off", "root"), **CONFIGS["m7"],
                    "bosphorus-local-brial": [*GB_BASE, "--gbfull", "1", "--gbengine", "0"],
                    "bosphorus-local-f5": [*GB_BASE, "--gbfull", "1", "--gbengine", "2"]}
SOLVER_LIMIT = 2
CHECKER_LIMIT = 60
MEMORY = 8 * 1024**3


def bosphorus():
    pin = json.loads((ROOT / "benchmarks/anf_baselines.json").read_text())["bosphorus"]
    folder = DEPS / "bosphorus"
    folder.mkdir(exist_ok=True)
    exe = folder / "bosphorus"
    archive = folder / "release.tar.gz"
    if not archive.is_file():
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as output:
            temporary = Path(output.name)
            try:
                with urllib.request.urlopen(pin["url"], timeout=20) as response:
                    shutil.copyfileobj(response, output)
                output.flush()
                if sha256(temporary) != pin["archive_sha256"]:
                    raise RuntimeError("Bosphorus archive digest mismatch")
                temporary.replace(archive)
            finally:
                temporary.unlink(missing_ok=True)
    if sha256(archive) != pin["archive_sha256"]:
        raise ValueError("Bosphorus archive digest mismatch")
    if not exe.is_file():
        with tarfile.open(archive) as tar:
            member = tar.getmember("bosphorus")
            if not member.isfile():
                raise ValueError("Bosphorus archive member must be a regular file")
            with tar.extractfile(member) as source, exe.open("xb") as output:
                shutil.copyfileobj(source, output)
        exe.chmod(0o755)
    if sha256(exe) != pin["binary_sha256"] or pin["commit"] not in capture([str(exe), "--version"]):
        raise ValueError("Bosphorus binary identity mismatch")
    return {**pin, "path": str(exe), "reported_version": capture([str(exe), "--version"])}


def check_bosphorus(stdout, formula):
    statuses = [line for line in stdout.splitlines() if line.startswith("s ")]
    if statuses == ["s ANF-UNSATISFIABLE"]:
        return "UNSAT", "UNCERTIFIED_UNSAT"
    if statuses == ["s ANF-SATISFIABLE"]:
        model = {}
        for line in stdout.splitlines():
            if not line.startswith("v "):
                continue
            for term in line.split()[1:]:
                match = re.fullmatch(r"(1\+)?x\((\d+)\)(\+1)?", term)
                if not match or match[1] and match[3]:
                    return "SAT", "INVALID_MODEL"
                var, value = int(match[2]) + 1, bool(match[1] or match[3])
                if var in model and model[var] != value:
                    return "SAT", "INVALID_MODEL"
                model[var] = value
        variables, rows = read_anf(formula)
        try:
            good = all(var in model for var in range(1, variables + 1)) and satisfies(rows, model)
        except KeyError:
            good = False
        return "SAT", "SOLVED" if good else "INVALID_MODEL"
    return "UNKNOWN", "MALFORMED_OUTPUT"


def trial(profile, modes, formula, folder, cpu, tools, baseline):
    folder.mkdir()
    proof, view, cnf, trace = (folder / name for name in ("query.proof", "query.hc", "query.cnf", "query.trace"))
    candidate = isinstance(modes, tuple)
    needs_trace = candidate and modes[0] != "off"
    if candidate:
        command = [tools["candidate"]["path"], "--anf-input", f"--anf={modes[0]}", f"--xor={modes[1]}",
                   "--proof-format=xor", "--emit-view", view, "--emit-cnf", cnf, "--proof", proof]
        if needs_trace:
            command += ["--emit-anf-trace", trace]
    else:
        command = [baseline["path"], "--verb", "0", "--threads", "1", *(modes or [])]
    proc = execute([*command, formula], folder, "solver", SOLVER_LIMIT, MEMORY, cpu, cwd=folder)
    stdout, stderr = (read_log(folder, proc[key]) for key in ("stdout", "stderr"))
    event = failure_kind(proc, stdout, stderr)
    result = {"solver": proc, "status": "UNKNOWN", "event": event, "checker": None,
              "artifacts": {}, "proof_bytes": proof.stat().st_size if proof.is_file() else None}
    if event:
        return result
    if not candidate:
        result["status"], result["event"] = check_bosphorus(stdout, formula) if proc["exit_code"] == 0 else (
            "UNKNOWN", "SOLVER_ERROR")
        return result
    try:
        status = read_status(stdout.splitlines())
    except ValueError:
        result["event"] = "MALFORMED_OUTPUT"
        return result
    result["status"] = status
    if proc["exit_code"] != {"SAT": 10, "UNSAT": 20, "UNKNOWN": 0}[status]:
        result["event"] = "STATUS_EXIT_MISMATCH"
        return result
    if status == "UNKNOWN":
        result["event"] = "INCONCLUSIVE"
        return result
    match = re.search(r"^c anf_stats (.*)$", stderr, re.M)
    if match:
        result["anf_stats"] = {key: float(value) for key, value in (field.split("=") for field in match[1].split())}
    validator = [sys.executable, ROOT / "tools/validate/anf.py", formula, "--view", view]
    if needs_trace:
        validator += ["--trace", trace]
    if status == "SAT":
        validator += ["--witness", folder / proc["stdout"]]
    else:
        validator += ["--cnf", cnf, "--proof", proof, "--drat", tools["drat-trim"]["path"],
                      "--cake", tools["cake_xlrup"]["path"]]
    check = execute(validator, folder, "checker", CHECKER_LIMIT, MEMORY, cpu)
    good = (not check["timed_out"] and check["exit_code"] == 0 and
            f"s VERIFIED {status}" in read_log(folder, check["stdout"]).splitlines())
    result.update(event="SOLVED" if good else "VALIDATION_FAILURE", checker=check,
                  artifacts={p.name: sha256(p) for p in (proof, view, cnf, trace) if p.is_file()})
    return result


def report(path, rows, profiles, instances, repeats):
    external = any(not isinstance(mode, tuple) for mode in profiles.values())
    notes = ["# Native ANF source-pipeline comparison", "",
             "Candidate wall time includes parsing, complete encoding, algebra and proof generation."]
    if external:
        notes.append("Bosphorus is a separate runtime reference. Its UNSAT answers lack a compatible certificate.")
    notes.extend(["", "| Profile | Certified | Uncertified UNSAT | Timeouts | Median certified PAR-2 |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    for profile in profiles:
        trials = [row for row in rows if row["profile"] == profile]
        counts = Counter(row["event"] for row in trials)
        scores = [sum(row["solver"]["wall_seconds"] if row["event"] == "SOLVED" else 2 * SOLVER_LIMIT
                      for row in trials if row["repeat"] == repeat) for repeat in range(repeats)]
        score = f"{median(scores):.5f} s" if isinstance(profiles[profile], tuple) else "—"
        notes.append(f"| {profile} | {counts['SOLVED']}/{len(trials)} | {counts['UNCERTIFIED_UNSAT']} | "
                     f"{counts['TIMEOUT']} | {score} |")
    notes.extend(["", "| Instance | " + " | ".join(profiles) + " |", "| --- |" + " ---: |" * len(profiles)])
    for instance in instances:
        cells = []
        for profile in profiles:
            trials = [r for r in rows if r["profile"] == profile and r["id"] == instance["id"]]
            solved = [r for r in trials if r["event"] in {"SOLVED", "UNCERTIFIED_UNSAT"}]
            wall = median(r["solver"]["wall_seconds"] * 1000 for r in solved) if solved else None
            cell = f"{wall:.2f} ms" if wall is not None else "—"
            cells.append(f"{cell} ({len(solved)}/{repeats})" + ("*" if any(
                r["event"] == "UNCERTIFIED_UNSAT" for r in solved) else ""))
        notes.append("| " + " | ".join([instance["id"], *cells]) + " |")
    if external:
        notes.extend(["", "* includes uncertified UNSAT answers from the external reference."])
    path.write_text("\n".join(notes) + "\n")


def run(args):
    if args.cpu not in os.sched_getaffinity(0) or not 1 <= args.repetitions <= 7:
        raise ValueError("invalid CPU or repetition count")
    profiles = CONFIGS[args.experiment]
    cases = list(samples(args.experiment))
    ceiling = len(cases) * len(profiles) * args.repetitions * SOLVER_LIMIT
    if not cases or ceiling > args.core_seconds or args.core_seconds > 900:
        raise ValueError(f"ANF schedule requires at most {ceiling} core-seconds")
    binary = args.candidate.resolve()
    tools, build = artifacts(binary)
    baseline = bosphorus() if any(not isinstance(mode, tuple) for mode in profiles.values()) else None
    output = args.output.resolve()
    output.mkdir(parents=True)
    inputs, cases_path = output / "inputs", output / "cases"
    inputs.mkdir()
    cases_path.mkdir()
    instances = []
    for name, family, params, rows in cases:
        content = "\n".join(rows) + "\n"
        temporary = inputs / f"{name}.anf"
        temporary.write_text(content)
        digest = sha256(temporary)
        stored = inputs / f"{digest}.anf"
        temporary.replace(stored)
        instances.append({"id": name, "family": family, "parameters": params, "sha256": digest,
                          "path": str(stored.relative_to(output))})
    schedule = [(profile, instance, repeat) for profile in profiles for instance in instances
                for repeat in range(args.repetitions)]
    random.Random(916711).shuffle(schedule)
    (output / "run.json").write_text(json.dumps({
        "source": source_identity(tools, binary), "dependencies": build, "tools": tools, "bosphorus": baseline,
        "checker_sha256": sha256(ROOT / "tools/validate/anf.py"),
        "argv": [sys.executable, *sys.argv], "instances": instances, "environment": environment(args.cpu),
        "limits": {"solver_seconds": SOLVER_LIMIT, "checker_seconds": CHECKER_LIMIT, "memory_bytes": MEMORY},
        "worst_case_solver_core_seconds": ceiling,
    }, indent=2) + "\n")
    print(f"{len(schedule)} trials, up to {ceiling} core-seconds", flush=True)
    logged = []
    with (output / "runs.jsonl").open("x", buffering=1) as raw:
        for index, (profile, instance, repeat) in enumerate(schedule):
            directory = cases_path / f"{index:04}"
            row = trial(profile, profiles[profile], output / instance["path"], directory, args.cpu, tools, baseline)
            row.update(profile=profile, id=instance["id"], repeat=repeat, folder=str(directory.relative_to(output)))
            logged.append(row)
            raw.write(json.dumps(row) + "\n")
            if row["event"] not in {"SOLVED", "TIMEOUT", "INCONCLUSIVE", "UNCERTIFIED_UNSAT"}:
                print(profile, instance["id"], row["event"], directory, flush=True)
    report(output / "report.md", logged, profiles, instances, args.repetitions)
    for instance in instances:
        answers = {r["status"] for r in logged if r["id"] == instance["id"] and
                   r["event"] in {"SOLVED", "UNCERTIFIED_UNSAT"}}
        if len(answers) > 1:
            raise ValueError(f"inconsistent solver statuses for {instance['id']}")
        expected = instance["parameters"].get("expected")
        if expected and answers - {expected}:
            raise ValueError(f"unexpected solver status for {instance['id']}")
    return int(any(r["event"] not in {"SOLVED", "TIMEOUT", "INCONCLUSIVE", "UNCERTIFIED_UNSAT"} for r in logged))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", choices=CONFIGS, default="m6")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--repetitions", type=int, default=4)
    parser.add_argument("--core-seconds", type=int, default=320)
    try:
        sys.exit(run(parser.parse_args()))
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        parser.exit(2, f"{error}\n")
