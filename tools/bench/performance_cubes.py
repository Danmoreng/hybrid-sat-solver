"""Freeze complete signed-AND miters and a single-witness cube boundary case."""
import argparse
from pathlib import Path
import random
import sys

from performance import BASE_PROFILES, ORDER_SEED, ROOT, dump, sha256
from performance_arithmetic import add, oracle, row_adder
from performance_gates import CircuitCnf, shuffled
sys.path.insert(0, str(ROOT / "tools/validate"))
from holdout_circuits import Bits


def multiplication(width, wallace, seed, mutation=False):
    rng = random.Random(seed)
    net = Bits(2 * width)
    left = [2 * (i + 1) for i in range(width)]
    right = [2 * (width + i + 1) for i in range(width)]
    rows = [[net.conjunction(a, b) for a in left] for b in right]
    size = 2 * width
    if wallace:
        columns = [[] for _ in range(size + 1)]
        for j, row in enumerate(rows):
            for i, value in enumerate(row):
                columns[i + j].append(value)
        while any(len(column) > 2 for column in columns[:size]):
            following = [[] for _ in columns]
            for bit, column in enumerate(columns[:size]):
                rng.shuffle(column)
                for i in range(0, len(column) - 2, 3):
                    low, high = add(net, *column[i:i+3])
                    following[bit].append(low)
                    following[bit + 1].append(high)
                following[bit].extend(column[len(column) // 3 * 3:])
            columns = following
        a, b = zip(*[(column + [0, 0])[:2] for column in columns[:size]], strict=True)
        outputs = row_adder(net, a, b)
    else:
        outputs = [0] * size
        for shift in rng.sample(range(width), width):
            outputs = row_adder(net, outputs, [0] * shift + rows[shift] + [0] * (width - shift))
    if mutation:
        guard = 1
        for bits, wires in zip((0x51, 0xe3), (left, right), strict=True):
            for index, value in enumerate(wires):
                guard = net.conjunction(guard, value ^ (1 ^ ((bits >> index) & 1)))
        outputs[width] = net.xor(outputs[width], guard)
    return net, outputs


def encode_miter(sources, width, switch):
    net = CircuitCnf(2 * width + switch)
    roots = []
    for source, outputs in sources:
        mapping = [0, *range(1, 2 * width + 1)]

        def literal(pin):
            if pin < 2:
                raise ValueError("benchmark gates should be constant-folded")
            return mapping[pin // 2] * (-1 if pin & 1 else 1)

        for a, b in source.definitions:
            mapping.append(net.conjunction(literal(a), literal(b)))
        roots.append([literal(output) for output in outputs])
    differences = []
    for a, b in zip(*roots, strict=True):
        differences.append(net.disjunction(net.conjunction(a, -b), net.conjunction(-a, b)))
    root = differences[0]
    for other in differences[1:]:
        root = net.disjunction(root, other)
    if switch:
        root = net.conjunction(root, 2 * width + 1)
    net.clauses.append([root])
    return net.variables, net.clauses


def materialize(output):
    output.mkdir(parents=True)
    cases = []
    for name, width, seed, switch, mutant, repeats in (
            ("full-8", 4, 180017, False, False, 11),
            ("full-10", 5, 180029, False, False, 11),
            ("full-12", 6, 180043, False, False, 11),
            ("full-16", 8, 180073, False, False, 3),
            ("full-17", 8, 180077, True, False, 3),
            ("one-model-17", 8, 180097, True, True, 11)):
        folder = output / name
        folder.mkdir()
        source, other, cnf = folder / "left.aag", folder / "right.aag", folder / "query.cnf"
        left = multiplication(width, False, seed)
        right = multiplication(width, True, seed + 1, mutant)
        for path, (net, signals) in ((source, left), (other, right)):
            net.write(path, signals)
        verified = oracle(source, other, width, True, "one-pair" if mutant else None)
        variables, clauses = encode_miter((left, right), width, switch)
        # Preserve the interface shape and proof semantics under signed variable IDs.
        cnf.write_text(shuffled(variables, clauses, seed ^ 143))
        cases.append(dict(id=name, family="counterexample" if mutant else "complete",
                          support=2 * width + switch, seed=seed, oracle=verified, repeats=repeats,
                          status="SAT" if mutant else "UNSAT",
                          files={label: {"path": str(path.relative_to(output)), "sha256": sha256(path)}
                                 for label, path in (("source", cnf), ("aig-left", source), ("aig-right", other))}))

    backend = BASE_PROFILES[0]
    profiles = {
        "frozen": {"backend": backend, "baseline": True},
        "ordinary": {"backend": backend},
        "candidate": {"backend": backend, "options": {"extra_flags": ["--cnf-cubes=covered"]}},
        "kissat": {"backend": "kissat"},
    }
    dump(output / "manifest.json", dict(format="cnf", order_seed=ORDER_SEED + 18, cases=cases, profiles=profiles,
                                       limits={"solver_wall_seconds": 30, "checker_wall_seconds": 180},
                                       core_seconds=30 * len(profiles) * sum(c["repeats"] for c in cases)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    materialize(parser.parse_args().output)
