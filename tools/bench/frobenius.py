"""Pinned Frobenius inputs and sequential paired runs with independent checks."""
import argparse
import csv
import hashlib
import json
import lzma
from pathlib import Path
import shlex
import subprocess
import sys
import time

from process import execute
from run import ROOT, artifacts, need, sha256
from profiles import failure_kind, read_log, run_case
from validate.model import read_model, read_status

MANIFEST = ROOT / "benchmarks/frobenius/manifest.json"
WORK = ROOT / "results/frobenius-m21-m32"
UPSTREAM = ROOT / ".deps/lukehutch-SAT-benchmarks"
REFERENCE = ROOT / "build/frobenius-reference/hybrid-sat"
KISSAT = REFERENCE.with_name("kissat")
CANDIDATE = ROOT / "build/release/hybrid-sat"
CHECK = ROOT / "tools/validate"
AIG = ["--aiger", "--copt=rewrite", "--expect", "0=1"]
CNF = ["--policy=adaptive-pivot", "--proof-format=auto-binary", "--xor-split=root",
       "--cdcl-chrono=backend", "--local-search=adaptive"]
MEMORY = 8 * 1024**3
FILE = 1024**3
CMS_SHA = ["--threads", "1", "--verb", "0", "--seed", "0"]


def record(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def prepare(manifest):
    target = WORK / "inputs"
    target.mkdir(parents=True, exist_ok=True)
    for entry in manifest["inputs"]:
        source = UPSTREAM / entry["path"]
        path = target / source.stem
        if path.is_file() and sha256(path) == entry["unpacked_sha256"]:
            continue
        blob = subprocess.check_output(["git", "-C", UPSTREAM, "cat-file", "blob",
                                        f'{manifest["commit"]}:{entry["path"]}'])
        actual = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest()
        need(actual == entry["git_blob"], f"changed archive {source}")
        content = lzma.decompress(blob)
        need(hashlib.sha256(content).hexdigest() == entry["unpacked_sha256"], f"changed input {path}")
        path.write_bytes(content)


def check_digest(case, witness):
    model = read_model(witness.read_text().splitlines(), 2**31 - 1)
    message = bytearray.fromhex(case["fixed_message"])
    variables = case.get("primary_variables", range(1, len(case["bits"]) + 1))
    for index, pos in zip(variables, case["bits"], strict=True):
        byte = 4 * (pos // 32) + 3 - (pos % 32) // 8
        message[byte] |= int(model[index]) << (pos % 8)
    need(hashlib.sha256(message).hexdigest() == case["digest"], f"incorrect SHA-256 digest for {witness}")


def sha_case(case, binary, flags, directory, timeout, cpu, kissat, *, cryptominisat=False):
    directory.mkdir(parents=True, exist_ok=True)
    source = Path(case["path"])
    aiger = source.suffix in {".aig", ".aag"}
    formula = source
    conversion = None
    assumptions = [arg for lit in case.get("assumptions", []) for arg in ("--assume", str(lit))]
    started = time.monotonic()
    if kissat and aiger:
        formula = directory / "converted.cnf"
        conversion = execute([REFERENCE, *AIG, *assumptions, "--compile-only", "--emit-cnf", formula, source],
                             directory, "convert", timeout, MEMORY, cpu, file_bytes=FILE)
        failure = failure_kind(conversion, "", "")
        if failure or conversion["exit_code"] != 0:
            return dict(event=failure or "CONVERSION_ERROR", conversion=conversion,
                        wall_seconds=time.monotonic() - started)
    remaining = timeout - (time.monotonic() - started)
    if remaining <= 0:
        return dict(event="TIMEOUT", conversion=conversion, wall_seconds=time.monotonic() - started)
    if kissat:
        command = [binary, "-q", formula]
    elif cryptominisat:
        command = [binary, *CMS_SHA, source]
    else:
        command = [binary, *(AIG if aiger else CNF), *flags, *assumptions, source]
    process = execute(command, directory, "solver", remaining, MEMORY, cpu, file_bytes=FILE)
    wall = time.monotonic() - started
    output = directory / process["stdout"]
    stdout = output.read_text()
    stderr = read_log(directory, process["stderr"])
    phases = {}
    for line in stderr.splitlines():
        fields = line.split()
        if len(fields) > 2 and fields[0] == "c" and fields[1] in {
            "packed_stats", "packed_fallback", "circuit_stats", "circuit_seconds", "copt_decision",
            "phase_seconds", "recovered_circuit", "recovery_phases", "recovery_detection"
        }:
            phases[fields[1]] = dict(field.split("=", 1) for field in fields[2:])
    row = dict(process=process, conversion=conversion, diagnostics=phases, wall_seconds=wall)
    if failure := failure_kind(process, stdout, stderr):
        return dict(row, event=failure)
    if process["exit_code"] != 10 or read_status(stdout.splitlines()) != "SAT":
        return dict(row, event="UNEXPECTED_ANSWER")
    digest_start = time.monotonic()
    if aiger and kissat:
        model = read_model(stdout.splitlines(), 2**31 - 1)
        output = directory / "projected.stdout"
        input_count = case.get("primary_inputs") or len(case["bits"])
        primary = [str(i if model[i] else -i) for i in range(1, input_count + 1)]
        output.write_text("s SATISFIABLE\nv " + " ".join(primary) + " 0\n")
    checker = ([CHECK / "circuit.py", source, "--expect", "0=1", *assumptions, "--witness", output] if aiger else
               [CHECK / "model.py", source, output])
    digest_status = None
    if "digest" in case:
        try:
            check_digest(case, output)
            digest_status = "VERIFIED"
        except (KeyError, ValueError) as error:
            digest_status = str(error)
    digest_s = time.monotonic() - digest_start
    check = execute([sys.executable, *checker], directory, "checker", 180, MEMORY, cpu)
    check_s = check["wall_seconds"] + digest_s
    verified = (check["exit_code"] == 0 and digest_status in (None, "VERIFIED")
                and "s VERIFIED SAT" in read_log(directory, check["stdout"]))
    return dict(row, event="SOLVED" if verified else "VALIDATION_FAILURE", checker=check,
                digest=digest_status, checker_seconds=check_s, total_seconds=wall + check_s)


def mixed_case(case, binary, flags, directory, timeout, cpu, kissat, tools, *, cryptominisat=False):
    if cryptominisat:
        profile, tool = "cms-default", "cryptominisat"
    elif kissat:
        profile, tool = "kissat", "kissat"
    else:
        profile, tool = "adaptive-structured-gated", "candidate"
    selected = dict(tools, **{tool: dict(path=str(binary), sha256=sha256(Path(binary)))})
    attempts = [directory, *sorted(directory.parent.glob(directory.name + "-retry*"))]
    if attempts[-1].exists():
        directory = directory.with_name(f"{directory.name}-retry{len(attempts)}")
    row = run_case(profile, selected, Path(case["path"]), directory,
                   dict(cpu=cpu, memory_bytes=MEMORY, solver_wall_seconds=timeout, file_bytes=FILE,
                        checker_wall_seconds=180, extended_checker=True, cake_heap_mib=3072,
                        cake_stack_mib=256), expected=case["expected"], extra_flags=flags)
    row["wall_seconds"] = row["process"]["wall_seconds"]
    checker = row["validation"]["process"]
    if checker:
        row["checker_seconds"] = checker["wall_seconds"]
        row["total_seconds"] = row["wall_seconds"] + row["checker_seconds"]
    return row


def cases(manifest, args):
    if args.cases_file:
        entries = json.loads(args.cases_file.read_text())
        return [entry for entry in entries if not args.cases or entry["id"] in args.cases]
    if args.track == "fresh":
        fresh = json.loads((ROOT / "benchmarks/frobenius/fresh.json").read_text())
        return [dict(row, path=str(WORK / "fresh" / (row["id"] + ".aig")))
                for row in fresh if not args.cases or row["id"] in args.cases]
    if args.track == "mixed":
        return [dict(row, id=row["instance"], path=str(WORK / "inputs" / Path(row["path"]).stem))
                for row in manifest["inputs"]
                if "instance" in row and (not args.cases or row["instance"] in args.cases)]
    selected = [int(case) for case in args.cases] or list(range(1, 33))
    result = []
    for k in selected:
        name = f"sha256_64r_k{k:02d}.{args.track}"
        entry, = (row for row in manifest["inputs"] if Path(row["path"]).stem == name)
        fixed_nonce = (0x9E3779B9 >> k) << k
        fixed_message = fixed_nonce.to_bytes(4, "big") + b"Benchmarks-SHA256-64R-Nonce-Scaling-v1"
        result.append(dict(id=f"k{k:02d}", path=str(WORK / "inputs" / name), bits=list(range(k)),
                           fixed_message=fixed_message.hex(), unpacked_sha256=entry["unpacked_sha256"],
                           digest="e43badc81a63e2304f9241f32ba294e7d1e6c082b7f8e41348fe911a17b3321e"))
    return result


def variants(specs, manifest, tools=None):
    selected = {}
    for spec in specs:
        name, *words = shlex.split(spec)
        need(name.replace("-", "").replace("_", "").isalnum() and name not in selected, f"invalid variant {name}")
        need(words, f"missing binary for {name}")
        alias = words[0]
        if alias in {"kissat-local", "cryptominisat"}:
            need(len(words) == 1, f"the {alias} variant takes no extra flags")
            if tools is None:
                tools, _ = artifacts(CANDIDATE)
            artifact = tools["kissat" if alias == "kissat-local" else alias]
            binary = Path(artifact["path"]).resolve()
            digest = artifact["sha256"]
        else:
            binary = {"reference": REFERENCE, "candidate": CANDIDATE, "kissat": KISSAT}.get(alias, Path(alias))
            binary = binary.resolve()
            digest = sha256(binary)
            if binary == REFERENCE:
                need(digest == manifest["binary_sha256"], "wrong reference binary")
            if binary == KISSAT:
                need(digest == manifest["kissat"]["binary_sha256"] and len(words) == 1, "wrong Kissat configuration")
        selected[name] = dict(binary=str(binary), sha256=digest, flags=words[1:],
                              kissat=binary == KISSAT or alias == "kissat-local")
        if alias == "cryptominisat":
            selected[name]["cryptominisat"] = True
    return selected


def run(args, manifest):
    rows = cases(manifest, args)
    need(rows, "no selected cases")
    for case in rows:
        need(sha256(Path(case["path"])) == case["unpacked_sha256"], f"wrong input for {case['id']}")
    tools = artifacts(CANDIDATE)[0] if args.track == "mixed" else None
    selected = variants(args.variant, manifest, tools)
    if any(variant.get("cryptominisat") for variant in selected.values()):
        need(all(Path(case["path"]).suffix == ".cnf" and not case.get("assumptions") for case in rows),
             "CryptoMiniSat requires plain CNFs without separate assumptions")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    config = dict(track=args.track, cpu=args.cpu, timeout=args.timeout, repetitions=args.repetitions,
                  stop=args.stop, cases=rows, variants=selected, solver_seed=0,
                  runner_sha256=sha256(Path(__file__)), source_head=subprocess.check_output(
                      ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    config_path = out / "run.json"
    if config_path.exists():
        previous = json.loads(config_path.read_text())
        need(all(previous[key] == config[key] for key in config if key not in {"runner_sha256", "source_head"}),
             f"configuration changed at {out}")
    else:
        record(config_path, config)
    consecutive = dict.fromkeys(selected, 0)
    for index, case in enumerate(rows):
        events = {name: [] for name in selected}
        for repetition in range(args.repetitions):
            order = list(selected)
            if (index + repetition) % 2:
                order.reverse()
            for name in order:
                directory = out / case["id"] / name
                directory.mkdir(parents=True, exist_ok=True)
                summary = directory / f"{repetition}.json"
                if summary.exists():
                    row = json.loads(summary.read_text())
                elif args.stop and consecutive[name] >= args.stop:
                    row = dict(event="SKIPPED")
                    record(summary, row)
                else:
                    variant = selected[name]
                    trial = directory / str(repetition)
                    argv = (case, variant["binary"], variant["flags"], trial, args.timeout, args.cpu, variant["kissat"])
                    cryptominisat = variant.get("cryptominisat", False)
                    if tools is None:
                        row = sha_case(*argv, cryptominisat=cryptominisat)
                    else:
                        row = mixed_case(*argv, tools, cryptominisat=cryptominisat)
                    record(summary, row)
                    print(case["id"], name, repetition, row["event"], row["wall_seconds"], flush=True)
                event = row["event"]
                capped_proof = (args.track == "mixed" and selected[name].get("cryptominisat")
                                and event == "FILE_LIMIT")
                need(event in {"SOLVED", "TIMEOUT", "SKIPPED"} or capped_proof,
                     f"failed validation or run at {summary}")
                events[name].append(event)
        for name, statuses in events.items():
            consecutive[name] = 0 if "SOLVED" in statuses else consecutive[name] + 1


def export(paths, output):
    fields = ("run", "track", "case", "input_sha256", "cpu", "seed", "timeout_s", "revision",
              "variant", "binary_sha256", "flags", "trial", "event", "status", "verified",
              "solver_s", "checker_s", "total_s", "conversion_s", "rss_kib", "proof_bytes",
              "stop", "support", "free_inputs", "batches", "words_per_batch", "assignments",
              "node_visits", "packed_s", "details")
    with output.open("w") as target:
        writer = csv.DictWriter(target, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for path in paths:
            config = json.loads((path / "run.json").read_text())
            for case in config["cases"]:
                for name, variant in config["variants"].items():
                    for repeat in range(config["repetitions"]):
                        summary = path / case["id"] / name / f"{repeat}.json"
                        if not summary.exists():
                            continue
                        row = json.loads(summary.read_text())
                        packed = row.get("diagnostics", {}).get("packed_stats", {})
                        writer.writerow({
                            "run": path.name, "track": config["track"], "case": case["id"],
                            "input_sha256": case["unpacked_sha256"], "cpu": config["cpu"],
                            "seed": config["solver_seed"], "timeout_s": config["timeout"],
                            "revision": config["source_head"], "variant": name, "binary_sha256": variant["sha256"],
                            "flags": shlex.join(variant["flags"]), "trial": repeat, "event": row["event"],
                            "status": row.get("status", "SAT" if row["event"] == "SOLVED" else ""),
                            "verified": row["event"] == "SOLVED", "solver_s": row.get("wall_seconds"),
                            "checker_s": row.get("checker_seconds"), "total_s": row.get("total_seconds"),
                            "conversion_s": (row.get("conversion") or {}).get("wall_seconds"),
                            "rss_kib": (row.get("process") or {}).get("peak_rss_kib"),
                            "proof_bytes": (row.get("proof") or {}).get("bytes"), "packed_s": packed.get("seconds"),
                            **{key: packed.get(key) for key in fields[21:28]},
                            "details": json.dumps({key: row[key] for key in
                                                   ("diagnostics", "xor_stats", "proof", "recovery_stats",
                                                    "policy_stats", "digest") if key in row}, separators=(",", ":")),
                        })


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("prepare")
    collect = sub.add_parser("export")
    collect.add_argument("output", type=Path)
    collect.add_argument("runs", nargs="+", type=Path)
    measure = sub.add_parser("run")
    measure.add_argument("track", choices=("aig", "cnf", "fresh", "mixed"))
    measure.add_argument("output", type=Path)
    measure.add_argument("cases", nargs="*")
    measure.add_argument("--cases-file", type=Path, help="manifest of derived or synthetic control cases")
    measure.add_argument("--variant", action="append", required=True, metavar="'NAME BINARY [FLAGS]'",
                         help="binary path or alias: candidate, reference, kissat, kissat-local, cryptominisat")
    measure.add_argument("--cpu", type=int, default=4)
    measure.add_argument("--timeout", type=float, default=10)
    measure.add_argument("--repetitions", type=int, default=3)
    measure.add_argument("--stop", type=int, default=0, help="consecutive missed cases before skipping per variant")
    args = cli.parse_args()
    manifest = json.loads(MANIFEST.read_text())
    if args.action == "prepare":
        prepare(manifest)
    elif args.action == "export":
        export(args.runs, args.output)
    else:
        run(args, manifest)


if __name__ == "__main__":
    main()
