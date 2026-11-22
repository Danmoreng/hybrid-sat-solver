"""Reproducible native XNF fixtures with specified parity-disjunction semantics."""
import random

from generate import pigeonhole, tseitin


def query(variables, rows):
    return f"p xnf {variables} {len(rows)}\n" + "".join(" ".join([*row, "0"]) + "\n" for row in rows)


def block(start, width):
    return "+".join(map(str, range(start, start + width)))


def chain(length, width):
    atoms = [block(1 + i * width, width) for i in range(length)]
    rows = [[atoms[0]], *[["-" + left, right] for left, right in zip(atoms, atoms[1:])], ["-" + atoms[-1]]]
    return query(length * width, rows)


def fanout(size, contradiction):
    atoms = [block(1 + i * 25, 25) for i in range(12)]
    rows = [[atoms[i % 12], str(301 + i)] for i in range(size)]
    rows += [[atoms[0]], ["-" + atoms[0]]] if contradiction else [[atom] for atom in atoms]
    return query(300 + size, rows)


def planted(seed):
    rng = random.Random(seed)
    n = 54
    witness = [0] + [rng.randrange(2) for _ in range(n)]
    rows = []
    for _ in range(90):
        members = []
        good = False
        for _ in range(3):
            support = sorted(rng.sample(range(1, n + 1), 5))
            rhs = rng.randrange(2)
            good |= sum(witness[var] for var in support) % 2 == rhs
            members.append(("" if rhs else "-") + "+".join(map(str, support)))
        if not good:
            members[0] = members[0][1:] if members[0].startswith("-") else "-" + members[0]
        rows.append(members)
    return query(n, rows)


def guarded(vertices, sat_mask, seed):
    variables = 2
    clauses = []
    for mask in range(4):
        guards = [str(-var if mask & (1 << (var - 1)) else var) for var in (1, 2)]
        size, _, equations = tseitin(dict(vertices=vertices, seed=seed + mask, sat=mask == sat_mask))
        for ids, rhs in equations:
            atom = ("" if rhs else "-") + "+".join(str(variables + var) for var in ids)
            clauses.append([*guards, atom])
        variables += size
    return query(variables, clauses)


def samples():
    yield "chain-short", "UNSAT", chain(9, 8)
    yield "chain-long", "UNSAT", chain(40, 12)
    yield "wide-fanout-sat", "SAT", fanout(600, False)
    yield "wide-fanout-unsat", "UNSAT", fanout(124, True)
    yield "planted-wide", "SAT", planted(545519)
    yield "two-switch-sat", "SAT", guarded(44, 3, 545527)
    yield "two-switch-unsat", "UNSAT", guarded(44, -1, 545527)
    yield "ordinary-pigeonhole", "UNSAT", query(56, [list(map(str, row)) for row in pigeonhole(7)])
