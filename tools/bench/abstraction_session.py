"""Measure cold and persistent plain-CNF subproblems with independent verification."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import random
from statistics import median
import subprocess

from generate import (abstraction_noise, affine_fixture, cube_guarded, deletion_backdoor_fixture, encode,
                      native_ripple_fixture, nested_guards, oversized_cycle, pigeonhole, planted_clauses, tseitin)
from profiles import run_case
from run import ROOT, artifacts, environment, need, sha256
from search_reduction import dump, observation_inputs, xor_clauses


def retained_base(spec):
    rng = random.Random(spec["seed"])
    variables = spec["variables"]
    free = range(9, variables + 1)
    planted = {var: bool(rng.getrandbits(1)) for var in free}
    base = [[-guard] for guard in range(1, 9)]
    base.extend(planted_clauses(rng, free, planted, 4 * len(free)))
    for var in rng.sample(free, 24):
        base.append([*range(1, 9), var if planted[var] else -var])
    # Long tautologies are source rows outside the initial relaxation partner.
    for _ in range(spec["noise"]):
        padding = rng.sample(free, 8)
        base.append([padding[0], -padding[0], *padding[1:]])
    return variables, base, []


def prepare(design, output):
    inputs = output / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    manifest = design.get("control_manifest", "abstraction.json")
    controls = {case["id"]: case for case in json.loads((ROOT / "benchmarks" / manifest).read_text())}
    cases = []
    for spec in design["fresh_cases"] + [controls[name] for name in design["control_cases"]]:
        if spec.get("kind") == "external-cnf":
            path = inputs / spec["source_file"]
            need(path.parent == inputs, "external control must use a filename")
            need(sha256(path) == spec["sha256"], "external control input hash mismatch")
            with path.open() as source:
                header = next(line for line in source if line.startswith("p cnf ")).split()
            cases.append(dict(name=spec["name"], file=path.name, family="external-cnf", input_sha256=spec["sha256"],
                              expected=spec["expected"], split="regression", variables=int(header[2]), clauses=int(header[3])))
            continue
        if spec.get("kind") == "native-ripple":
            variables, clauses, equations = native_ripple_fixture(spec)
        elif spec.get("kind") == "binary-forest":
            variables, clauses, equations = observation_inputs(spec["components"], spec["seed"], True)
            if spec.get("ternary"):
                extra, _, high = tseitin({"vertices": 48, "seed": spec["seed"] + 1, "sat": True})
                equations.extend(([variables + var for var in ids], rhs) for ids, rhs in high)
                variables += extra
            if not spec.get("native"):
                clauses.extend(xor_clauses(equations))
                equations = []
        elif spec.get("kind") == "oversized-cycle":
            variables, clauses, equations = oversized_cycle(spec)
        elif spec.get("kind") == "tseitin":
            variables, clauses, equations = tseitin(spec)
        elif spec.get("kind") == "planted":
            variables = spec["variables"]
            ids = range(1, variables + 1)
            rng = random.Random(spec["seed"])
            clauses = planted_clauses(rng, ids, {var: bool(rng.getrandbits(1)) for var in ids}, spec["count"])
            equations = []
        elif spec.get("kind") == "affine-system":
            variables, clauses, equations = affine_fixture(spec)
        elif spec.get("kind") == "deletion-backdoor":
            variables, clauses = deletion_backdoor_fixture(spec)
            equations = []
        elif spec.get("kind") == "nested-guards":
            variables, clauses = nested_guards(spec)
            equations = []
        elif spec.get("kind") == "cube-guarded":
            variables, clauses = cube_guarded(spec)
            equations = []
        elif spec.get("kind") == "pigeonhole":
            variables = spec["holes"] * (spec["holes"] + 1)
            clauses = pigeonhole(spec["holes"])
            equations = []
        elif spec.get("core") == "retained-base":
            variables, clauses, equations = retained_base(spec)
        else:
            variables, clauses, equations = abstraction_noise(spec)
        native = spec.get("native", False)
        need(native or not equations, "plain CNF fixture contains native equations")
        name = spec.get("name", spec.get("id"))
        filename = name + (".xnf" if native else ".cnf")
        path = inputs / filename
        data = encode(variables, clauses, equations)
        if path.exists():
            need(data == path.read_text(), f"locked input changed: {name}")
        else:
            path.write_text(data)
        family = spec.get("core", spec["kind"] if "kind" in spec else "")
        cases.append(dict(name=name, file=filename, family=family, input_sha256=sha256(path),
                          expected=spec.get("expected", spec.get("expected_status")),
                          split="confirmation" if "name" in spec else "regression",
                          variables=variables, clauses=len(clauses), **({"native": True} if native else {})))
    lock = output / "cases.json"
    if lock.exists():
        need(json.loads(lock.read_text()) == cases, "case lock changed")
    else:
        dump(lock, cases)
    return cases


def run(args):
    design = json.loads(args.design.read_text())
    cases = prepare(design, args.output)
    if not args.candidate:
        print(f"Frozen {len(cases)} input hashes")
        return
    need(args.prior is not None, "scoring requires the prior executable")
    candidate = args.candidate.resolve()
    tools, dependencies = artifacts(candidate)
    prior = args.prior.resolve()
    modes = design["comparison"]
    labels = design.get("comparison_labels", ["certified-cold", "persistent", "same-route-rebuild"])
    cohort = [("prior", modes[0], {**tools, "candidate": {"path": str(prior), "sha256": sha256(prior)}}),
              *[(label, mode, tools) for label, mode in zip(labels, modes, strict=True)]]
    limits = dict(cpu=design["cpu"], solver_wall_seconds=design["solver_seconds"],
                  checker_wall_seconds=design["checker_seconds"], memory_bytes=design["address_space_bytes"],
                  file_bytes=design["proof_file_bytes"], extended_checker=True)
    lock = dict(design_sha256=sha256(args.design), cases_sha256=sha256(args.output / "cases.json"),
                source=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                prior_sha256=sha256(prior), candidate_sha256=sha256(candidate),
                flags_sha256=sha256(candidate.with_name("compile_commands.json")),
                cadical=dependencies["pins"]["cadical"]["commit"], host=environment(limits["cpu"]),
                policy=design["policy"], cohort=[(name, mode) for name, mode, _ in cohort], limits=limits,
                scheduled_solver_core_seconds=len(cases) * len(cohort) * design["repetitions"]
                * limits["solver_wall_seconds"])
    path = args.output / "freeze.json"
    if path.exists():
        saved = json.loads(path.read_text())
        stable = {key for key in lock if key not in ("host", "cohort")}
        need(all(lock[key] == saved[key] for key in stable) and [list(x) for x in lock["cohort"]] == saved["cohort"],
             "abstraction comparison configuration changed")
    else:
        dump(path, lock)
    trials = []
    component_traces = []
    for index, case in enumerate(cases):
        formula = args.output / "inputs" / case["file"]
        need(sha256(formula) == case["input_sha256"], "input digest changed")
        for repeat in range(design["repetitions"]):
            rotate = (index + repeat) % len(cohort)
            for position, (label, mode, solvers) in enumerate(cohort[rotate:] + cohort[:rotate]):
                target = args.output / "runs" / case["name"] / label / str(repeat)
                stored = target / "trial.json"
                flags = [mode] if isinstance(mode, str) else mode
                if stored.exists():
                    row = json.loads(stored.read_text())
                else:
                    raw = run_case("frontier-flat", solvers, formula, target, limits,
                                   expected=case["expected"], extra_flags=(*design["policy"], *flags),
                                   native=case.get("native", False))
                    solver, checker = raw["process"], raw["validation"]["process"] or {}
                    component, work = raw["component_stats"] or {}, raw["cdcl_stats"] or {}
                    sessions = [call for call in raw["cdcl_calls"] if call.get("session")]
                    row = dict(case=case["name"], family=case["family"], split=case["split"], result=raw["status"],
                               variant=label, repeat=repeat, rotation_position=position, event=raw["event"],
                               failure=raw["validation"]["detail"], input_sha256=case["input_sha256"],
                               solver_sha256=raw["solver"]["sha256"], solver_s=solver["wall_seconds"],
                               checker_s=checker.get("wall_seconds"),
                               checked_s=solver["wall_seconds"] + (checker.get("wall_seconds") or 0),
                               solver_rss_kib=solver["peak_rss_kib"], checker_rss_kib=checker.get("peak_rss_kib"),
                               proof_bytes=(raw["proof"] or {}).get("bytes"), session_queries=len(sessions),
                               session_conflicts=sum(call["conflicts"] for call in sessions),
                               session_decisions=sum(call["decisions"] for call in sessions),
                               session_propagations=sum(call["propagations"] for call in sessions))
                    for key in ("abstraction_rounds", "abstraction_sessions", "abstraction_clauses_loaded",
                                "abstraction_certificate_replays", "refinement_rows", "abstraction_fallbacks",
                                "cube_leaves", "cube_sessions", "cube_replay_leaves", "cube_reused_fallbacks",
                                "cube_fallbacks", "adaptive_nodes", "adaptive_splits", "adaptive_probes",
                                "adaptive_closed", "adaptive_specialists", "adaptive_packed", "adaptive_replay",
                                "adaptive_work", "adaptive_fallbacks", "backdoor_nodes", "backdoor_work",
                                "backdoor_class", "backdoor_width", "backdoor_leaves", "backdoor_fallbacks"):
                        row[key] = component.get(key)
                    for key in ("backend_constructions", "backend_queries", "conflicts", "decisions", "propagations"):
                        row[key] = work.get(key)
                    xor = raw["xor_stats"] or {}
                    for key in ("affine_rank", "affine_nullity", "affine_status", "affine_stop", "affine_provenance_work",
                                "affine_provenance_bytes", "active_initial", "inactive_initial", "gated_initial",
                                "observed_variables", "split_groups", "split_blocks", "graph_conflict_rows", "root_clauses",
                                "components", "omitted", "fill_in"):
                        row[key] = xor.get(key)
                    projection = raw["affine_reduction"] or {}
                    for key in ("rank", "stop", "coordinates", "domain", "assignments", "nodes", "parameterize_us",
                                "rebuild_us", "enumerate_us", "reconstruct_us"):
                        row[f"projection_{key}"] = projection.get(key)
                    if work:
                        for key in ("backend_constructions", "backend_queries", "conflicts", "decisions", "propagations"):
                            need(sum(call[key] for call in raw["cdcl_calls"]) == work[key], f"bad aggregate {key}")
                    dump(target / "raw.json", raw)
                    dump(stored, row)
                    print(row["case"], label, repeat, row["event"], flush=True)
                if "--xor-component-stats" in flags:
                    detail = json.loads((target / "raw.json").read_text())["xor_components"]
                    need(sum(state["observed"] for state in detail) == (row["observed_variables"] or 0),
                         "per-component observation counts disagree")
                    component_traces.extend(dict(case=case["name"], variant=label, repeat=repeat, **state)
                                            for state in detail)
                trials.append(row)
    if component_traces:
        dump(args.output / "component-traces.json", component_traces)
    with (args.output / "trials.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, trials[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(trials)
    groups = defaultdict(list)
    for row in trials:
        groups[(row["case"], row["variant"])].append(row)
    summary = []
    for (case, label), rows in sorted(groups.items()):
        scored = [r["checked_s"] if r["event"] == "SOLVED" else
                  2 * (limits["solver_wall_seconds"] + limits["checker_wall_seconds"]) for r in rows]
        summary.append(dict(case=case, variant=label, checked_par2_median_s=median(scored),
                            constructions=median(r["backend_constructions"] or 0 for r in rows),
                            verified=sum(r["event"] == "SOLVED" for r in rows), trials=len(rows)))
    dump(args.output / "summary.json", summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    parser.add_argument("output", type=lambda path: Path(path).resolve())
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--prior", type=Path)
    run(parser.parse_args())
