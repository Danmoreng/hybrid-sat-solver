"""Freeze complete and partial signed CNF circuit recovery cases."""
import argparse
from pathlib import Path
import random
import subprocess

from performance import BASE_PROFILES, BASE_SHA256, ORDER_SEED, ROOT, dump, sha256
from performance_gates import CircuitCnf, shuffled
from generate import encode
import sys
sys.path.insert(0, str(ROOT / "tools/validate"))
from holdout_circuits import reduced_hash
from run import load_suite
from validate.model import read_formula


class Logic(CircuitCnf):
    def __init__(self, inputs, rng):
        super().__init__(inputs)
        self.values = [False] + [bool(rng.getrandbits(1)) for _ in range(inputs)]

    def at(self, pin):
        return self.values[abs(pin)] ^ (pin < 0)

    def conjunction(self, a, b):
        self.values.append(self.at(a) and self.at(b))
        return super().conjunction(a, b)

    def parity(self, a, b):
        self.values.append(self.at(a) ^ self.at(b))
        self.variables += 1
        q = self.variables
        self.clauses.extend([[-a, -b, -q], [a, b, -q], [a, -b, q], [-a, b, q]])
        return q

    def mux(self, s, a, b):
        self.values.append(self.at(a if self.at(s) else b))
        self.variables += 1
        q = self.variables
        self.clauses.extend([[-s, -a, q], [-s, a, -q], [s, -b, q], [s, b, -q]])
        return q


def circuit(seed, width, steps, kind, extra=""):
    rng = random.Random(seed)
    net = Logic(width, rng)
    state = list(range(1, width + 1))
    for i in range(steps):
        signs = [rng.choice((-1, 1)) * v for v in rng.sample(state, 3)]
        a, b, c = signs
        if i % 4 < 2:
            bit = net.conjunction(a, b)
        elif kind == "xor" or kind == "mixed" and i % 4 == 2:
            bit = net.parity(a, b)
        else:
            bit = net.mux(c, a, b)
        state[i % width] = bit
    for q in state:
        net.clauses.append([q if net.at(q) else -q])
    if extra == "missing":
        del net.clauses[2]
    if extra in {"partial", "contradiction"}:
        fresh = list(range(net.variables + 1, net.variables + 26))
        phase = {v: rng.choice((-1, 1)) for v in fresh}
        phase.update({v: 1 if net.at(v) else -1 for v in range(1, width + 1)})
        pool = [*range(1, width + 1), *fresh]
        for _ in range(132):
            row = [rng.choice((-1, 1)) * v for v in rng.sample(pool, 5)]
            if not any(phase[abs(lit)] * lit > 0 for lit in row):
                row[0] = -row[0]
            net.clauses.append(row)
        net.variables = fresh[-1]
        if extra == "contradiction":
            a, b = fresh[-2:]
            net.clauses.extend([[a, b], [-a, b], [a, -b], [-a, -b]])
    return net.variables, net.clauses


def cycle():
    clauses = [[-1, 2], [-1, 3], [1, -2, -3], [-2, 1], [-2, 3], [2, -1, -3],
               [-1, -3, -4], [1, 3, -4], [1, -3, 4], [-1, 3, 4], [4]]
    return 4, clauses


def hash_input(directory, baseline, rounds, width, seed):
    directory.mkdir()
    query, _ = reduced_hash(directory, rounds, width, seed, True)
    source, cnf = directory / "left.aag", directory / "query.cnf"
    assertions = [arg for condition in query["expect"] for arg in ("--expect", condition)]
    subprocess.run([baseline, "--aiger", "--compile-only", "--copt=rewrite", "--emit-cnf", cnf,
                    *assertions, source], check=True, capture_output=True)
    variables, rows = read_formula(cnf)
    return variables, [list(lits) for _, lits in rows]


def materialize(output, baseline):
    if sha256(baseline) != BASE_SHA256:
        raise ValueError("wrong circuit-encoding baseline")
    output.mkdir(parents=True)
    cases = []

    def add(name, family, variables, clauses, seed, status):
        for variant in ("plain", "signed"):
            title = f"{name}-{variant}"
            target = output / f"{title}.cnf"
            contents = encode(variables, clauses) if variant == "plain" else shuffled(variables, clauses, seed ^ 49211)
            target.write_text(contents)
            cases.append(dict(id=title, family=family, variants_of=name, seed=seed, status=status, repeats=11,
                              files={"source": {"path": target.name, "sha256": sha256(target)}}))

    for (name, width, steps, kind, seed, extra, status) in (
            ("mixed-xor", 15, 252, "xor", 170019, "", "SAT"),
            ("mixed-mux", 14, 224, "mux", 170029, "", "SAT"),
            ("mixed-xor-mux", 16, 416, "mixed", 170033, "", "SAT"),
            ("partial-residual", 16, 236, "mixed", 170041, "partial", "SAT"),
            ("partial-contradiction", 14, 202, "mixed", 170047, "contradiction", "UNSAT"),
            ("missing-definition", 14, 212, "mixed", 170057, "missing", "SAT")):
        family = "control" if extra in {"missing", "contradiction"} else "partial" if extra else kind
        add(name, family, *circuit(seed, width, steps, kind, extra), seed, status)
    add("cyclic-drivers", "control", *cycle(), 170071, "SAT")
    for rounds, width, seed in ((3, 15, 170099), (4, 16, 170111)):
        name = f"optimized-query-{rounds}"
        add(name, "optimized", *hash_input(output / name, baseline, rounds, width, seed), seed, "SAT")

    backend = BASE_PROFILES[0]
    profiles = {"frozen": {"backend": backend, "baseline": True}, "ordinary": {"backend": backend}}
    for tag, mode in (("xor", "xor"), ("mux", "mux"), ("candidate", "cone")):
        profiles[tag] = {"backend": backend, "options": {"extra_flags": [f"--cnf-circuit={mode}"]}}
    profiles["kissat"] = {"backend": "kissat"}
    for case in cases:
        if case["family"] == "optimized":
            case["profiles"] = [p for p in profiles if p != "kissat"]
    dump(output / "manifest.json", dict(format="cnf", order_seed=ORDER_SEED + 17, cases=cases, profiles=profiles,
                                       limits={"solver_wall_seconds": 30, "checker_wall_seconds": 180},
                                       core_seconds=30 * sum(c["repeats"] * len(c.get("profiles", profiles)) for c in cases)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", type=Path, required=True)
    args = parser.parse_args()
    materialize(args.output, args.baseline.resolve())
