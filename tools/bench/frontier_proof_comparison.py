"""Compare frontier proof checkers on a locked set of generated UNSAT inputs."""
import argparse
import csv
import json
from pathlib import Path
import random

from generate import encode, frontier_path
from profiles import run_case
from run import artifacts, environment, need, sha256
from search_reduction import STRUCTURAL, dump, xor_clauses


def prepare(output, design):
    inputs = output / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    cases = []
    for entry in design["source_rows"]:
        variables, clauses, xors = frontier_path(dict(stages=entry["stages"], grouped=True, sat=False))
        rng = random.Random(entry["seed"])
        labels = rng.sample(range(1, variables + 1), variables)
        clauses = [[labels[abs(lit) - 1] * (-1 if lit < 0 else 1) for lit in row] for row in clauses]
        xors = [([labels[lit - 1] for lit in row], rhs) for row, rhs in xors]
        rng.shuffle(clauses)
        rng.shuffle(xors)
        for native in (False, True):
            path = inputs / (entry["id"] + (".xnf" if native else ".cnf"))
            data = encode(variables, clauses if native else clauses + xor_clauses(xors), xors if native else ())
            if path.exists():
                need(path.read_text() == data, f"locked frontier input changed: {path.name}")
            else:
                path.write_text(data)
            cases.append(dict(**entry, file=path.name, native=native, sha256=sha256(path)))
    lock = output / "cases.json"
    if lock.exists():
        need(json.loads(lock.read_text()) == cases, "case lock changed")
    else:
        lock.write_text(json.dumps(cases, indent=2) + "\n")
    return cases


def compare(args):
    design = json.loads(args.design.read_text())
    output = args.output.resolve()
    cases = prepare(output, design)
    if not args.candidate:
        return
    need(args.reference_checker is not None, "comparison requires a reference checker")
    current, _ = artifacts(args.candidate.resolve())
    reference = args.reference_checker.resolve()
    ref_tools = {**current, "component_checker": {"path": str(reference), "sha256": sha256(reference)}}
    limits = {key: design[key] for key in ("cpu", "solver_wall_seconds", "checker_wall_seconds",
                                          "memory_bytes", "file_bytes")}
    limits["extended_checker"] = True
    study = [("numeric", "frontier", current),
             ("ordered-reference-checker", "frontier-ordered", ref_tools),
             ("ordered-packed-checker", "frontier-ordered", current)]
    lock = dict(design_sha256=sha256(args.design), cases_sha256=sha256(output / "cases.json"),
                environment=environment(limits["cpu"]), solver_sha256=current["candidate"]["sha256"],
                reference_checker_sha256=sha256(reference.with_name("frontier.py")),
                packed_checker_sha256=sha256(Path(current["component_checker"]["path"]).with_name("frontier.py")),
                limits=limits, flags=list(STRUCTURAL))
    manifest = output / "freeze.json"
    if manifest.exists():
        frozen = json.loads(manifest.read_text())
        need({k: v for k, v in lock.items() if k != "environment"} ==
             {k: v for k, v in frozen.items() if k != "environment"}, "comparison configuration changed")
    else:
        dump(manifest, lock)
    rows = []
    for index, case in enumerate(cases):
        formula = output / "inputs" / case["file"]
        need(sha256(formula) == case["sha256"], "input bytes changed")
        proofs = set()
        for repeat in range(design["repetitions"]):
            rotate = (index + repeat) % len(study)
            for position, (variant, mode, tools) in enumerate(study[rotate:] + study[:rotate]):
                folder = output / "trials" / case["file"] / variant / str(repeat)
                saved = folder / "trial.json"
                if saved.is_file():
                    row = json.loads(saved.read_text())
                else:
                    raw = run_case("frontier-flat", tools, formula, folder, limits, native=case["native"],
                                   expected="UNSAT", extra_flags=(*STRUCTURAL, f"--decompose={mode}"))
                    solver, checker = raw["process"], raw["validation"].get("process") or {}
                    proof = raw["proof"] or {}
                    row = dict(case=case["file"], input_sha256=case["sha256"], variant=variant,
                               repeat=repeat, position=position, event=raw["event"],
                               failure=raw["validation"]["detail"], solver_s=solver["wall_seconds"],
                               checker_s=checker.get("wall_seconds"),
                               total_s=solver["wall_seconds"] + (checker.get("wall_seconds") or 0),
                               solver_rss_kib=solver["peak_rss_kib"], checker_rss_kib=checker.get("peak_rss_kib"),
                               proof_bytes=proof.get("bytes"), proof_sha256=proof.get("sha256"))
                    dump(folder / "processes.json", raw)
                    dump(saved, row)
                if variant != "numeric" and row["event"] == "SOLVED":
                    proofs.add(row["proof_sha256"])
                rows.append(row)
                print(case["file"], variant, repeat, row["event"], flush=True)
        need(len(proofs) <= 1, "ordered checker comparison received different proof bytes")
    with (output / "trials.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--reference-checker", type=Path)
    compare(parser.parse_args())
