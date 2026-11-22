"""Freeze degree-two Tseitin instances and inapplicability controls."""
import argparse
from itertools import product
from pathlib import Path

from performance import ORDER_SEED, dump, sha256
from generate import encode, tseitin


def graph(vertices, seed, sat):
    variables, clauses, rows = tseitin(dict(vertices=vertices, seed=seed, sat=sat))
    assert not clauses
    return variables, rows


def data():
    for vertices, seed in ((48, 190027), (104, 190031), (168, 190043), (260, 190051)):
        yield f"odd-{vertices}", "target", graph(vertices, seed, False), seed, "UNSAT", 3 if vertices > 168 else 11
    yield "even-64", "control", graph(64, 190057, True), 190057, "SAT", 11
    left_n, left = graph(38, 190063, False)
    right_n, right = graph(58, 190067, True)
    combination = left + [([v + left_n for v in args], rhs) for args, rhs in right]
    yield "two-components", "control", (left_n + right_n, combination), 190063, "UNSAT", 11
    variables, rows = graph(48, 190073, True)
    edge = rows[0][0][0]
    extra = next(i for i, (support, _) in enumerate(rows) if edge not in support)
    rows = [([*vars, edge] if i == extra else vars, i == extra or edge in vars)
            for i, (vars, _) in enumerate(rows)]
    assert sum(rhs for _, rhs in rows) % 2 == 1
    yield "third-occurrence", "control", (variables, rows), 190073, "SAT", 11


def clausal(rows):
    return [[-var if bit else var for var, bit in zip(support, values, strict=True)]
            for support, rhs in rows for values in product((0, 1), repeat=len(support))
            if sum(values) % 2 != rhs]


def materialize(output):
    for native in (False, True):
        directory = output / ("native" if native else "cnf")
        directory.mkdir(parents=True)
        cases = []
        for name, family, (variables, rows), seed, status, repeats in data():
            target = directory / (name + (".xnf" if native else ".cnf"))
            target.write_text(encode(variables, [], rows) if native else encode(variables, clausal(rows)))
            cases.append(dict(id=name, family=family, seed=seed, status=status, repeats=repeats,
                              rows=len(rows), variables=variables,
                              files={"source": {"path": target.name, "sha256": sha256(target)}}))
        baseline = "xor-native-root-split" if native else "xor-root-split"
        flags = {"extra_flags": ["--proof-format=xor-binary"], "native": native}
        profiles = {
            "frozen": {"backend": baseline, "baseline": True, "options": flags},
            "ordinary": {"backend": baseline, "options": flags},
            "candidate": {"backend": baseline, "options": {**flags, "extra_flags":
                          [*flags["extra_flags"], "--xor-graph=degree-two"]}},
            "cms-parity": {"backend": "cms-native" if native else "cms-parity", "options": {"native": native}},
        }
        dump(directory / "manifest.json", dict(format="cnf", order_seed=ORDER_SEED + 19 + native, cases=cases,
                                              profiles=profiles, limits={"solver_wall_seconds": 30,
                                              "checker_wall_seconds": 180},
                                              core_seconds=30 * sum(c["repeats"] for c in cases) * len(profiles)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    materialize(parser.parse_args().output)
