"""Compare two release builds on matched AIGER queries and shuffled DIMACS allocation problems."""
import argparse
import json
import lzma
from pathlib import Path
import random
import sys

from run import ROOT, artifacts, environment, load_suite, run_case, sha256
from circuit_run import flags, run_case as run_circuit_pipeline
from generate import encode, pigeonhole
sys.path.insert(0, str(ROOT / "tools/validate"))
from holdout import download
from holdout_circuits import reduced_hash
from process import execute


def generate(directory):
    cases = {}
    for rounds, bits, seed, sat in [(3, 15, 2401, True), (4, 17, 2411, True),
                                    (4, 17, 2423, True), (1, 18, 2437, False)]:
        name = f"aig-{rounds}r-{bits}b-{seed}"
        target = directory / name
        target.mkdir(parents=True)
        query, _ = reduced_hash(target, rounds, bits, seed, sat)
        cases[name] = (target / "left.aag", query, "SAT" if sat else "UNSAT")
    for holes, relaxed, seed in [(7, False, 2441), (8, False, 2459), (8, True, 2467)]:
        rng = random.Random(seed)
        clauses = pigeonhole(holes)
        if relaxed:
            clauses.pop()  # one pair can share one capacity group
        n = holes * (holes + 1)
        perm = [0, *rng.sample(range(1, n + 1), n)]
        clauses = [[perm[v] if v > 0 else -perm[-v] for v in row] for row in clauses]
        for row in clauses:
            rng.shuffle(row)
        rng.shuffle(clauses)
        name = f"allocate-{holes}-{seed}"
        target = directory / (name + ".cnf")
        target.write_text(encode(n, clauses))
        cases[name] = (target, None, "SAT" if relaxed else "UNSAT")
    return cases


def public_inputs(directory):
    directory.mkdir()
    cases = {}
    for row in json.loads((ROOT / "benchmarks/structure-public.json").read_text())["cases"]:
        name = f"public-{row['position']}"
        archive = directory / (name + ".xz")
        download(row["url"], archive, row["archive_sha256"], row["bytes"])
        formula = directory / (name + ".cnf")
        formula.write_bytes(lzma.decompress(archive.read_bytes()))
        if sha256(formula) != row["cnf_sha256"]:
            raise ValueError(f"decoded input hash mismatch for {name}")
        cases[name] = (formula, None, None)
    return cases


def circuit_trial(binary, source, query, directory, limits, tools):
    directory.mkdir(parents=True)
    opts = flags(query, source.parent)
    view, cnf, proof = [directory / name for name in ("query.hc", "query.cnf", "proof.drat")]
    args = [binary, "--aiger", "--copt=rewrite", *opts, "--emit-view", view,
            "--emit-cnf", cnf, "--proof", proof, source]
    p = execute(args, directory, "solver", limits["solver_wall_seconds"], limits["memory_bytes"], limits["cpu"])
    result = {"process": p, "event": "TIMEOUT" if p["timed_out"] else "SOLVER_ERROR"}
    if p["timed_out"] or p["exit_code"] not in (10, 20):
        return result
    status = "SAT" if p["exit_code"] == 10 else "UNSAT"
    checker = [sys.executable, ROOT / "tools/validate/circuit.py", source, *opts]
    if status == "SAT":
        checker += ["--witness", directory / p["stdout"]]
    else:
        checker += ["--view", view, "--cnf", cnf, "--proof", proof, "--cadical", tools["cadical"]["path"],
                    "--drat", tools["drat-trim"]["path"]]
    checked = execute(checker, directory, "checker", limits["checker_wall_seconds"], limits["memory_bytes"], limits["cpu"])
    good = (not checked["timed_out"] and checked["exit_code"] == 0 and
            f"s VERIFIED {status}" in (directory / checked["stdout"]).read_text().splitlines())
    return {**result, "validation": {"process": checked}, "status": status,
            "event": "SOLVED" if good else "VALIDATION_FAILURE"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--old", type=Path, required=True)
    cli.add_argument("--new", type=Path, default=ROOT / "build/release/hybrid-sat")
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--cpu", type=int, required=True)
    lane = cli.add_mutually_exclusive_group()
    lane.add_argument("--abc-only", action="store_true", help="run ABC with the old solver on the same AIGER queries")
    lane.add_argument("--public", action="store_true", help="run four locked public inputs at 60 seconds")
    lane.add_argument("--analogue-manifest", type=Path,
                     help="use the frozen 30-case identical-CNF manifest instead of generating target fixtures")
    args = cli.parse_args()
    out = args.output.resolve()
    tools, _ = artifacts(args.new.resolve())
    old = {"path": str(args.old.resolve()), "sha256": sha256(args.old)}
    limits = dict(cpu=args.cpu, memory_bytes=8 * 1024**3, solver_wall_seconds=30, checker_wall_seconds=180)
    out.mkdir(parents=True)
    if args.public:
        limits.update(solver_wall_seconds=60, extended_checker=True, cake_heap_mib=3072,
                      cake_stack_mib=256, file_bytes=1024**3)
        cases = public_inputs(out / "inputs")
    elif args.analogue_manifest:
        manifest = args.analogue_manifest.resolve()
        metadata = load_suite("analogue30", manifest, False)
        cases = {row["instance_id"]: (manifest.parent / row["path"], None, row.get("expected_status"))
                 for row in metadata["instances"]}
    else:
        cases = generate(out / "inputs")
    ids = {name: {"sha256": sha256(file), "query": query, "expected": expected}
           for name, (file, query, expected) in cases.items()}
    (out / "schedule.json").write_text(json.dumps(dict(inputs=ids, old=old, artifacts=tools, limits=limits,
                                                       host=environment(args.cpu), order_seed=2473), indent=2))
    repetitions = (1,) if args.public else (1, 2, 3)
    schedule = [(name, tag, rep) for name, (_, query, _) in cases.items()
                for tag in (("old", "new") if query else ("old", "new", "kissat")) for rep in repetitions]
    if args.abc_only:
        schedule = [(name, "abc", rep) for name, (_, query, _) in cases.items() if query for rep in repetitions]
    random.Random(2473).shuffle(schedule)
    bad = False
    with (out / "trials.jsonl").open("x", buffering=1) as raw:
        for name, tag, rep in schedule:
            source, query, expected = cases[name]
            folder = out / name / tag / str(rep)
            config = {**tools, "candidate": old} if tag in ("old", "abc") else tools
            if tag == "abc":
                folder.parent.mkdir(parents=True, exist_ok=True)
                result = run_circuit_pipeline("abc", {"source": source.name, "query": query}, config, source.parent,
                                              folder, args.cpu, solver_limit=limits["solver_wall_seconds"])
                result["process"] = {"wall_seconds": result["wall_seconds"]}
            elif query:
                result = circuit_trial(config["candidate"]["path"], source, query, folder, limits, tools)
            else:
                profile = "kissat" if tag == "kissat" else "adaptive-structured-gated"
                result = run_case(profile, config, source, folder, limits, expected=expected)
            if result["event"] == "SOLVED" and expected and result["status"] != expected:
                result["event"] = "WRONG_ANSWER"
            bad |= result["event"] not in ("SOLVED", "TIMEOUT")
            raw.write(json.dumps(dict(case=name, tag=tag, repetition=rep, **result)) + "\n")
    return int(bad)


if __name__ == "__main__":
    sys.exit(main())
