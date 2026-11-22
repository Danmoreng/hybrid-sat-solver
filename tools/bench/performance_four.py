"""Lock fresh random 4-CNF densities and mixed-width search controls."""
import argparse
import json
from pathlib import Path
import random
import shutil

from performance import BASE_PROFILES, ORDER_SEED, ROOT, dump, sha256
from generate import encode


BACKEND = BASE_PROFILES[0]
PROFILES = {
    "frozen": {"backend": BACKEND, "baseline": True},
    "ordinary": {"backend": BACKEND},
    "walk": {"backend": BACKEND, "options": {"extra_flags": ["--local-search=4cnf-walk"]}},
    "candidate": {"backend": BACKEND, "options": {"extra_flags": ["--local-search=4cnf-phases"]}},
    "kissat": {"backend": "kissat"},
    "cadical-full": {"backend": "cadical-full"},
}
LIMITS = {"solver_wall_seconds": 30, "checker_wall_seconds": 180}


def generated(variables, widths, seed, planted=False):
    rng = random.Random(seed)
    assignment = [None, *rng.choices((-1, 1), k=variables)] if planted else None
    clauses = []
    for width in widths:
        row = [rng.choice((-1, 1)) * v for v in rng.sample(range(1, variables + 1), width)]
        if assignment and not any(assignment[abs(v)] * v > 0 for v in row):
            index = rng.randrange(width)
            row[index] *= -1
        clauses.append(row)
    return encode(variables, clauses)


def materialize(output, analogue):
    output.mkdir(parents=True)
    inputs = output / "inputs"
    inputs.mkdir()
    cases = []

    def add(name, family, target, *, seed, n, count, planted=False, status=None):
        cases.append(dict(id=name, family=family, seed=seed, variables=n, clauses=count, planted=planted,
                          status=status, repeats=11,
                          files={"source": {"path": str(target.relative_to(output)), "sha256": sha256(target)}}))

    for index, count in enumerate((686, 725, 764)):
        for seed in range(150131 + 12 * index, 150135 + 12 * index):
            name = f"random4-{count}-{seed}"
            target = inputs / (name + ".cnf")
            target.write_text(generated(78, [4] * count, seed))
            add(name, "random4", target, seed=seed, n=78, count=count)
    for seed, planted in ((150221, False), (150223, False), (150227, True), (150229, True)):
        name = f"mixed-{seed}"
        target = inputs / (name + ".cnf")
        widths = [3 + i % 3 for i in range(648)]
        random.Random(seed ^ 501).shuffle(widths)
        target.write_text(generated(78, widths, seed, planted))
        add(name, "mixed", target, seed=seed, n=78, count=len(widths), planted=planted,
            status="SAT" if planted else None)
    target = inputs / "planted3.cnf"
    target.write_text(generated(196, [3] * 891, 150233, True))
    add("planted3", "planted3", target, seed=150233, n=196, count=891, planted=True, status="SAT")
    baseline = json.loads((ROOT / "benchmarks/performance/baseline.json").read_text())
    history = baseline["cases"][-1]
    target = inputs / (history["id"] + ".cnf")
    shutil.copyfile(analogue / history["files"]["source"]["path"], target)
    assert sha256(target) == history["files"]["source"]["sha256"]
    add(history["id"], "diagnosis", target, seed=120121, n=78, count=725)

    dump(output / "manifest.json", dict(format="cnf", order_seed=ORDER_SEED + 15, cases=cases, profiles=PROFILES,
                                       limits=LIMITS, core_seconds=30 * len(cases) * 11 * len(PROFILES)))
    diagnostic_cases = [{**case, "repeats": 3} for case in cases if case["family"] in {"random4", "diagnosis"}]
    diagnostic_profiles = {"frozen": PROFILES["frozen"], "cadical-counts": {"backend": "cadical-full-stats"}}
    dump(output / "diagnostic.json", dict(format="cnf", order_seed=ORDER_SEED + 150, cases=diagnostic_cases,
                                         profiles=diagnostic_profiles, limits=LIMITS,
                                         core_seconds=30 * len(diagnostic_cases) * len(diagnostic_profiles) * 3))


def upper_density(output):
    output.mkdir(parents=True)
    cases = []
    for count in (799, 818):
        for seed in range(150401 + count - 799, 150406 + count - 799):
            name = f"random4-{count}-{seed}"
            target = output / (name + ".cnf")
            target.write_text(generated(78, [4] * count, seed))
            cases.append(dict(id=name, family="random4-upper", seed=seed, variables=78, clauses=count,
                              repeats=11, files={"source": {"path": target.name, "sha256": sha256(target)}}))
    dump(output / "manifest.json", dict(format="cnf", order_seed=ORDER_SEED + 151, cases=cases,
                                       profiles=PROFILES, limits=LIMITS,
                                       core_seconds=30 * len(cases) * len(PROFILES) * 11))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--analogue", type=Path, default=ROOT / "results/m12/analogue")
    parser.add_argument("--upper", action="store_true")
    args = parser.parse_args()
    if args.upper:
        upper_density(args.output)
    else:
        materialize(args.output, args.analogue)
