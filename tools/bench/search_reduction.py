"""Freeze and run paired, independently checked search-reduction pilot trials."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from itertools import product
from pathlib import Path
import random
from statistics import median
import subprocess

from generate import encode, frontier_path, pigeonhole, planted_clauses
from profiles import run_case, solver_argv
from run import ROOT, artifacts, environment, need, sha256


REPEATS = 3
CPU = 5
LADDER = ((96, None), (640, 518321), (960, 518327))
CORE_LIMITS = {"cpu": CPU, "solver_wall_seconds": 2, "checker_wall_seconds": 180,
          "memory_bytes": 8 * 1024**3, "file_bytes": 1024**3, "extended_checker": True}
LIMITS = {name: {**CORE_LIMITS, "solver_wall_seconds": limit}
          for name, limit in (("telemetry", 2), ("frontier", 2), ("xor", 8))}
PROMOTION = {"target_checked_gain": 0.20, "general_par2_loss_ceiling": 0.05,
             "allow_coverage_loss": False, "allow_new_rejections": False}
PLAIN = ("--counting=off", "--timing")
STRUCTURAL = (*PLAIN, "--xor=off", "--proof-format=auto-binary", "--cdcl-chrono=off")


def dump(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temp.replace(path)


def xor_clauses(equations):
    return [[-var if bit else var for var, bit in zip(scope, bits)]
            for scope, rhs in equations for bits in product((0, 1), repeat=len(scope)) if sum(bits) % 2 != rhs]


def observation_inputs(components, seed, sat):
    rng = random.Random(seed)
    width = 256
    equations = []
    first = last = first_rhs = 0
    for block in range(components):
        columns = list(range(block * width + 1, (block + 1) * width + 1))
        rng.shuffle(columns)
        for left, right in zip(columns, columns[1:]):
            rhs = rng.randrange(2)
            if left == columns[0]:
                first, last, first_rhs = left, right, rhs
            equations.append(([left, right], rhs))
    clauses = [] if sat else [[first], [last if first_rhs else -last]]
    return components * width, clauses, equations


def prepare(output):
    output.mkdir(parents=True, exist_ok=True)
    inputs = output / "inputs"
    inputs.mkdir(exist_ok=True)
    cases = []

    def add(name, family, study, variables, clauses, equations, sat, *, seed=None, split="regression", native=False):
        target = inputs / (name + (".xnf" if native else ".cnf"))
        source = encode(variables, clauses if native else clauses + xor_clauses(equations), equations if native else ())
        if target.is_file():
            need(target.read_text() == source, f"locked fixture changed: {target.name}")
        else:
            target.write_text(source)
        cases.append(dict(name=name, family=family, study=study, file=target.name, sha256=sha256(target),
                          native=native, expected="SAT" if sat else "UNSAT", seed=seed, split=split,
                          variables=variables, rows=int(source.split("\n", 1)[0].split()[-1])))

    add("ordinary-php5", "ordinary", "telemetry", 20, pigeonhole(4), [], False)
    cube_clauses = []
    for mask in range(4):
        guard = [-var if mask & (1 << (var - 1)) else var for var in (1, 2)]
        cube_clauses.extend(([*guard, 3 + mask], [*guard, -3 - mask]) * 4)
    add("four-closed-cubes", "cubes", "telemetry", 7, cube_clauses, [([7], 0)], False, native=True)
    abstraction = [[-var] for var in range(1, 9)] + [list(range(1, 10))]
    abstraction += [[1, -1, 5, 6, 7, 8, 9, 10, 11]] * 128
    add("two-refinement-rounds", "abstraction", "telemetry", 11, abstraction, [([1], 0)], True, native=True)

    for stages, seed in LADDER:
        for sat in (True, False):
            code = "sat" if sat else "unsat"
            variables, clauses, equations = frontier_path(dict(stages=stages, grouped=seed is not None, sat=sat))
            if seed is not None:
                rng = random.Random(seed + int(sat))
                permutation = rng.sample(range(1, variables + 1), variables)
                clauses = [[permutation[abs(lit) - 1] * (1 if lit > 0 else -1) for lit in row] for row in clauses]
                equations = [([permutation[var - 1] for var in scope], rhs) for scope, rhs in equations]
                rng.shuffle(clauses)
                rng.shuffle(equations)
            split = "confirmation" if seed is not None else "regression"
            family = "renamed-path" if seed is not None else "ordered-path"
            stem = f"path-{stages}-{code}"
            add(stem + "-cnf", family, "frontier", variables, clauses, equations, sat, seed=seed, split=split)
            add(stem + "-native", family, "frontier", variables, clauses, equations, sat, seed=seed, split=split, native=True)

    rng = random.Random(518351)
    ids = range(1, 121)
    clauses = planted_clauses(rng, ids, {i: bool(rng.randrange(2)) for i in ids}, 500)
    add("dense-planted", "general", "frontier", 120, clauses, [], True, seed=518351, split="confirmation")
    add("general-php6", "general", "frontier", 30, pigeonhole(5), [], False)

    for components, seed, sat in ((6, 518401, True), (136, 518419, True), (136, 518423, False)):
        variables, clauses, equations = observation_inputs(components, seed, sat)
        suffix = f"{components}-{'sat' if sat else 'unsat'}"
        family = "observation-overflow" if components > 6 else "observation-small"
        add(f"observation-{suffix}-cnf", family, "xor", variables, clauses, equations, sat, seed=seed,
            split="confirmation")
        add(f"observation-{suffix}-native", family, "xor", variables, clauses, equations, sat, seed=seed,
            split="confirmation", native=True)

    design = dict(cases=cases, limits=LIMITS, repetitions=REPEATS, promotion=PROMOTION,
                  smt_sibling=CPU + 6, protocols={"xor_wrapper_chrono": "off",
                                                "upstream_chrono": "off", "upstream_proof": "DRAT",
                                                "xor_wrapper_proof": "XLRUP"})
    path = output / "design.json"
    if path.is_file():
        need(json.loads(path.read_text()) == design, "frozen design has changed")
    else:
        dump(path, design)
    print(f"Prepared {len(cases)} hash-locked cases")


def variants(case):
    if case["study"] == "telemetry":
        mode = {"ordinary": "off", "abstraction": "abstraction", "cubes": "cubes"}[case["family"]]
        return [(build, build, "frontier-flat", (*STRUCTURAL, f"--decompose={mode}"))
                for build in ("baseline", "accounting")]
    if case["study"] == "xor":
        result = [(name, "observation", profile, (*PLAIN, "--cdcl-chrono=off", *flags))
                  for name, profile, flags in (
                      ("off", "xor-off", ()), ("root", "xor-root", ()),
                      ("all", "xor-pivot", ("--xor-observation=all",)),
                      ("active", "xor-pivot", ("--xor-observation=active",)))]
        return result + ([("upstream", "observation", "cadical-nochrono-stats", ())] if not case["native"] else [])
    result = [(name, "current", "frontier-flat", (*STRUCTURAL, f"--decompose={mode}"))
              for name, mode in (("flat", "off"), ("numeric", "frontier"), ("ordered", "frontier-ordered"))]
    return result + ([("kissat", "current", "kissat", ())] if not case["native"] else [])


def inventory(output, args, design):
    release = args.current.resolve()
    upstream, dependencies = artifacts(release)
    paths = {key: getattr(args, key).resolve() for key in ("baseline", "accounting", "observation", "current")}
    pins = {key: {"path": str(path), "sha256": sha256(path)} for key, path in paths.items()}
    record = dict(design_sha256=sha256(output / "design.json"), host=environment(CPU), binaries=pins,
                  source_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                  compiler=subprocess.check_output(["c++", "--version"], text=True).splitlines()[0],
                  compile_flags_sha256=sha256(release.with_name("compile_commands.json")),
                  dependency_pins=dependencies["pins"], upstream=upstream,
                  scheduled_solver_core_seconds=sum(len(variants(case)) *
                      design["limits"][case["study"]]["solver_wall_seconds"] for case in design["cases"])
                  * design["repetitions"])
    path = output / "freeze.json"
    if path.is_file():
        frozen = json.loads(path.read_text())
        for key in ("design_sha256", "binaries", "source_commit", "compile_flags_sha256", "dependency_pins"):
            need(record[key] == frozen[key], f"frozen configuration changed: {key}")
    else:
        dump(path, record)
    return upstream, pins


def run(output, args):
    design = json.loads((output / "design.json").read_text())
    tools, binaries = inventory(output, args, design)
    for sequence, case in enumerate(design["cases"]):
        if case["study"] not in args.stage:
            continue
        limits = design["limits"][case["study"]]
        formula = output / "inputs" / case["file"]
        need(sha256(formula) == case["sha256"], f"fixture changed: {case['name']}")
        cohort = variants(case)
        for repeat in range(design["repetitions"]):
            offset = (sequence + repeat) % len(cohort)
            for order, (label, build, profile, flags) in enumerate(cohort[offset:] + cohort[:offset]):
                folder = output / "trials" / case["study"] / case["name"] / label / str(repeat)
                record = folder / "trial.json"
                solver = {**tools, "candidate": binaries[build]}
                args_vector = solver_argv(profile, solver, formula, folder / "proof", native=case["native"],
                                          extra_flags=flags)
                flags_end = -3 if profile not in ("cadical-nochrono-stats", "kissat") else -2
                configuration = dict(case=case, solver=str(args_vector[0]), flags=list(args_vector[1:flags_end]),
                                     limits=limits, repeat=repeat, position=order, profile=profile)
                if record.is_file():
                    need(json.loads(record.read_text())["configuration"] == configuration,
                         f"saved trial configuration changed: {record}")
                    continue
                result = run_case(profile, solver, formula, folder, limits, native=case["native"],
                                  expected=case["expected"], extra_flags=flags)
                result.update(case=case, variant=label, repeat=repeat, rotation_position=order, build=build,
                              effective_flags=configuration["flags"], configuration=configuration)
                dump(record, result)
                print(case["study"], case["name"], label, repeat, result["event"], flush=True)


def summarize(output):
    records = [json.loads(path.read_text()) for path in sorted((output / "trials").glob("*/*/*/*/trial.json"))]
    flat = []
    cohorts = defaultdict(list)
    for row in records:
        case = row["case"]
        solver, checker = row["process"], row["validation"].get("process") or {}
        verified = row["event"] == "SOLVED"
        cdcl = row["cdcl_stats"] or {}
        component = row["component_stats"] or {}
        xor = row["xor_stats"] or {}
        proof = row["proof"] or {}
        total = solver["wall_seconds"] + (checker.get("wall_seconds") or 0)
        item = dict(study=case["study"], family=case["family"], case=case["name"], input_sha256=case["sha256"],
                    split=case["split"], native=case["native"], variant=row["variant"], build=row["build"],
                    solver_sha256=row["solver"]["sha256"], flags=" ".join(row["effective_flags"]),
                    repetition=row["repeat"], rotation_position=row["rotation_position"], event=row["event"],
                    result=row["status"], verified=verified, solver_s=solver["wall_seconds"],
                    checker_s=checker.get("wall_seconds"), total_s=total, solver_rss_kib=solver["peak_rss_kib"],
                    checker_rss_kib=checker.get("peak_rss_kib"), proof_bytes=proof.get("bytes"),
                    failure_category=row["validation"]["detail"] if not verified else "")
        for key in ("backend_constructions", "backend_queries", "conflicts", "decisions", "propagations", "ticks"):
            item[key] = cdcl.get(key)
        for key in ("frontier", "frontier_states", "frontier_width", "frontier_numeric_width", "frontier_reordered",
                    "frontier_order_us", "frontier_preflight_stops", "cube_leaves", "abstraction_rounds"):
            item[key] = component.get(key)
        for key in ("observed_variables", "active_initial", "inactive_initial", "disabled", "propagations", "conflicts"):
            item["xor_" + key] = xor.get(key)
        item["backend_eliminations"] = (sum(call["eliminated"] for call in row["cdcl_calls"])
                                        if row["cdcl_calls"] else None)
        flat.append(item)
        cohorts[(case["study"], case["family"], case["name"], row["variant"])].append(item)
    need(flat, "no trials to summarize")
    with (output / "trials.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, flat[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(flat)
    groups = defaultdict(list)
    for (study, family, name, variant), rows in cohorts.items():
        successful = [row for row in rows if row["verified"]]
        limits = LIMITS[study]
        scores = [row["total_s"] if row["verified"] else 2 * (limits["solver_wall_seconds"] + limits["checker_wall_seconds"])
                  for row in rows]
        solver_scores = [row["solver_s"] if row["verified"] else 2 * limits["solver_wall_seconds"]
                         for row in rows]
        groups[(study, family, variant)].append(dict(case=name, verified=len(successful), trials=len(rows),
            checked_median_s=median(scores), solver_median_s=median(solver_scores),
            failures=dict(Counter(row["event"] for row in rows if not row["verified"]))))
    summary = [{"study": study, "family": family, "variant": variant,
                "verified": sum(row["verified"] for row in rows), "trials": sum(row["trials"] for row in rows),
                "checked_par2_sum_s": sum(row["checked_median_s"] for row in rows),
                "solver_par2_sum_s": sum(row["solver_median_s"] for row in rows), "cases": rows}
               for (study, family, variant), rows in sorted(groups.items())]
    dump(output / "summary.json", summary)
    for row in summary:
        print(row["study"], row["family"], row["variant"], f"{row['verified']}/{row['trials']}",
              f"{row['checked_par2_sum_s']:.4f} s checked PAR-2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "run", "summary"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--stage", action="append", choices=("telemetry", "xor", "frontier"))
    for build in ("baseline", "accounting", "observation", "current"):
        parser.add_argument("--" + build, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if args.phase == "run":
        if not all(getattr(args, build) for build in ("baseline", "accounting", "observation", "current")):
            parser.error("run requires --baseline, --accounting, --observation and --current")
        args.stage = args.stage or ("telemetry", "xor", "frontier")
        run(output, args)
    elif args.phase == "prepare":
        prepare(output)
    else:
        summarize(output)


if __name__ == "__main__":
    main()
