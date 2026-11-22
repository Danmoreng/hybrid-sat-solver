"""Lock fresh signed gate-sharing CNFs and controls."""
import argparse
import json
from pathlib import Path
import random
import shutil

from performance import BASE_PROFILES, ORDER_SEED, ROOT, dump, sha256
from generate import encode


def shuffled(variables, clauses, seed):
    rng = random.Random(seed)
    names = [0, *rng.sample(range(1, variables + 1), variables)]
    for var in range(1, variables + 1):
        if rng.getrandbits(1):
            names[var] *= -1
    rows = [[names[abs(lit)] if lit > 0 else -names[abs(lit)] for lit in clause] for clause in clauses]
    for row in rows:
        rng.shuffle(row)
    rng.shuffle(rows)
    return encode(variables, rows)


class CircuitCnf:
    def __init__(self, inputs):
        self.variables = inputs
        self.clauses = []

    def conjunction(self, left, right):
        self.variables += 1
        output = self.variables
        self.clauses.extend([[-output, left], [-output, right], [output, -left, -right]])
        return output

    def disjunction(self, left, right):
        return -self.conjunction(-left, -right)


def duplicate_pair(copies, seed, mutant=False, sat=False):
    inputs = 24
    net = CircuitCnf(inputs)
    rng = random.Random(seed)
    shared = [rng.choice((-1, 1)) * v for v in rng.sample(range(1, inputs + 1), 7)]

    def cone(change):
        args = shared.copy()
        if change:
            args[3] *= -1
        a, b, c, d, e, f, g = args
        p = net.conjunction(a, b)
        q = net.conjunction(c, d)
        r = net.disjunction(p, q)
        s = net.conjunction(e, f)
        t = net.disjunction(s, g)
        return net.conjunction(r, t)

    def side(flip):
        signals = [cone(flip and i == 0) for i in range(copies)]
        while len(signals) > 1:
            signals = [net.disjunction(signals[i], signals[i+1]) for i in range(0, len(signals)-1, 2)] + (
                signals[-1:] if len(signals) % 2 else [])
        return signals[0]

    root, other = side(False), side(mutant)
    if sat:
        net.clauses.extend([[root], [other]])
    else:
        net.clauses.extend([[root, other], [-root, -other]])
    return shuffled(net.variables, net.clauses, seed ^ 767)


def unique_cones(size, seed):
    net = CircuitCnf(24)
    signal = 1
    for i in range(size):
        pin = 2 + i % 23
        signal = net.conjunction(signal, pin)
    net.clauses.append([signal])
    return shuffled(net.variables, net.clauses, seed)


def materialize(output, analogue):
    output.mkdir(parents=True)
    cases = []
    for name, copies, seed, group, expected in (
            ("duplicate-384", 384, 160031, "target", "UNSAT"),
            ("duplicate-1040", 1040, 160037, "target", "UNSAT"),
            ("duplicate-1728", 1728, 160039, "target", "UNSAT"),
            ("duplicate-sat", 1237, 160043, "target", "SAT"),
            ("inverted-signal", 981, 160051, "control", "SAT"),
            ("distinct-gates", 7800, 160057, "control", "SAT")):
        source = output / f"{name}.cnf"
        text = (unique_cones(copies, seed) if name == "distinct-gates" else
                duplicate_pair(copies, seed, mutant=name == "inverted-signal", sat=name == "duplicate-sat"))
        source.write_text(text)
        cases.append(dict(id=name, family=group, status=expected, seed=seed, size=copies, repeats=11,
                          files={"source": {"path": source.name, "sha256": sha256(source)}}))
    baseline = json.loads((ROOT / "benchmarks/performance/baseline.json").read_text())
    historical = next(c for c in baseline["cases"] if c["id"] == "13-duplicate-equivalence")
    item = historical["files"]["source"]
    source = output / "13-duplicate-equivalence.cnf"
    shutil.copyfile(analogue / item["path"], source)
    assert sha256(source) == item["sha256"]
    cases.append({**historical, "family": "diagnosis", "status": "UNSAT",
                  "files": {"source": {"path": source.name, "sha256": item["sha256"]}}})
    backend = BASE_PROFILES[0]
    profiles = {
        "frozen": {"backend": backend, "baseline": True},
        "ordinary": {"backend": backend},
        "candidate": {"backend": backend, "options": {"extra_flags": ["--cnf-share=exact"]}},
        "kissat": {"backend": "kissat"},
    }
    dump(output / "manifest.json", dict(format="cnf", order_seed=ORDER_SEED + 16, cases=cases, profiles=profiles,
                                       limits={"solver_wall_seconds": 30, "checker_wall_seconds": 180},
                                       core_seconds=30 * len(cases) * 11 * len(profiles)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--analogue", type=Path, default=ROOT / "results/m12/analogue")
    args = parser.parse_args()
    materialize(args.output, args.analogue)
