"""Native ANF comparison inputs with documented variable and equation semantics."""
import random


def lifted_tseitin(vertices, seed, contradiction):
    rng = random.Random(seed)
    cycle = {tuple(sorted((i, (i + 1) % vertices))) for i in range(vertices)}
    permutation = list(range(vertices))
    while True:
        rng.shuffle(permutation)
        matching = {tuple(sorted(pair)) for pair in zip(permutation[::2], permutation[1::2])}
        if not cycle & matching:
            break
    edges = sorted(cycle | matching)
    rows = []
    for edge, _ in enumerate(edges):
        a, b, c, h = (f"x{4 * edge + i}" for i in range(4))
        rows += [f"{a} + {b} + {c}", f"{a}*{b} + {b}*{c} + {h}"]
    incident = [[] for _ in range(vertices)]
    for index, (left, right) in enumerate(edges):
        incident[left].append(index)
        incident[right].append(index)
    charges = [rng.randrange(2) for _ in range(vertices)]
    charges[-1] = sum(charges[:-1]) % 2
    for vertex, indexes in enumerate(incident):
        for offset in (1, 3):
            literals = [f"x{4 * edge + offset}" for edge in indexes]
            if charges[vertex] ^ (offset == 3 and contradiction and vertex in (0, 1)):
                literals.append("1")
            rows.append(" + ".join(literals))
    return rows


def random_nonlinear(variables, seed, nonlinear):
    rng = random.Random(seed)
    witness = [rng.randrange(2) for _ in range(variables)]
    rows = []
    for pivot in range(variables):
        terms = {(pivot,)}
        while len(terms) < (8 if nonlinear else 6):
            terms.add(tuple(sorted(rng.sample(range(variables), rng.randint(1, 2) if nonlinear else 1))))
        parity = sum(all(witness[x] for x in term) for term in terms) % 2
        rows.append(" + ".join(["*".join(f"x{x}" for x in term) for term in sorted(terms)]
                               + (["1"] if parity else [])))
    return rows


def dense_quadratic(variables, equations, seed, planted):
    rng = random.Random(seed)
    model = [rng.randrange(2) for _ in range(variables)]
    rows = []
    for _ in range(equations):
        terms = set()
        while len(terms) < 7:
            terms.add(tuple(sorted(rng.sample(range(variables), rng.randrange(1, 3)))))
        rhs = sum(all(model[var] for var in term) for term in terms) % 2 if planted else rng.randrange(2)
        rows.append(" + ".join(["*".join(f"x{var}" for var in term) for term in sorted(terms)] + (["1"] if rhs else [])))
    return rows


def rectangular_product(width, left_one, right_one, unsat, missing=False):
    left = [f"x{i}" for i in range(width)]
    right = [f"x{i}" for i in range(width, 2 * width)]
    terms = [f"{a}*{b}" for a in left for b in right]
    if missing:
        terms.pop(0)
    if left_one:
        terms.extend(right)
    if right_one:
        terms.extend(left)
    if left_one and right_one:
        terms.append("1")
    return [" + ".join(terms),
            " + ".join(left + (["1"] if not left_one else [])),
            " + ".join(right + (["1"] if right_one != unsat else []))]


def relation(inputs, outputs, values):
    rows = []
    for bit, var in enumerate(outputs):
        coefficients = [(value >> bit) & 1 for value in values]
        for i in range(len(inputs)):
            select = 1 << i
            for mask in range(len(values)):
                if mask & select:
                    coefficients[mask] ^= coefficients[mask ^ select]
        terms = [f"x{var}"]
        terms.extend("*".join(f"x{v}" for i, v in enumerate(inputs) if mask & (1 << i)) or "1"
                     for mask, member in enumerate(coefficients) if member)
        rows.append(" + ".join(terms))
    return rows


def collision_cone(width, seed, output_first, unsat):
    permutation = list(range(1 << width))
    random.Random(seed).shuffle(permutation)
    variables = range(3 * width)
    output, a, b = (variables[:width], variables[width:2 * width], variables[2 * width:]) if output_first else (
        variables[2 * width:], variables[:width], variables[width:2 * width])
    need = f"x{a[0]} + x{b[0]}" + (" + 1" if unsat else "")
    return relation(a, output, permutation) + relation(b, output, permutation) + [need]


def multiplication_cone(target):
    product = [(assignment & 7) * (assignment >> 3) for assignment in range(64)]
    output = range(6, 12)
    return relation(range(6), output, product) + [
        f"x{var}" + (" + 1" if target & (1 << bit) else "") for bit, var in enumerate(output)]


def samples(experiment):
    if experiment in {"m6", "m6-confirm"}:
        graph_cases = (((18, 941221), (30, 941227), (44, 941233)) if experiment == "m6"
                       else ((20, 951341), (34, 951353), (42, 951359)))
        for size, seed in graph_cases:
            for unsat in (False, True):
                spec = dict(vertices=size, seed=seed, contradiction=unsat)
                outcome = "unsat" if unsat else "sat"
                yield f"lifted-{size}-{outcome}", f"lifted-{outcome}", spec, lifted_tseitin(**spec)
        for nonlinear in (True, False):
            spec = dict(variables=16, seed=941251 if nonlinear else 941261, nonlinear=nonlinear)
            yield "mq-control" if nonlinear else "affine-control", "control", spec, random_nonlinear(**spec)

    elif experiment == "m7":
        specifications = ((8, 10, 965731, True), (8, 12, 965741, False),
                          (10, 13, 965747, True), (10, 16, 965753, False),
                          (12, 15, 965759, True), (12, 18, 965761, False))
        for variables, equations, seed, planted in specifications:
            spec = dict(variables=variables, equations=equations, seed=seed, planted=planted)
            marker = "planted" if planted else "random"
            yield f"mq-{variables}-{marker}", "nonlinear", spec, dense_quadratic(**spec)
        spec = dict(variables=14, seed=965779, nonlinear=False)
        yield "affine-m7", "control", spec, random_nonlinear(**spec)
        yield "field-pair", "structured", {}, ["x0*x1 + x2", "x1*x2 + x3", "x0*x3 + 1", "x1"]

    elif experiment == "factor":
        for width, left_one, right_one in ((6, False, False), (12, True, False), (24, True, True)):
            for unsat in (False, True):
                spec = dict(width=width, left_one=left_one, right_one=right_one, unsat=unsat)
                yield f"rectangle-{width}-{'unsat' if unsat else 'sat'}", "rectangle", spec, rectangular_product(**spec)
        spec = dict(width=6, left_one=False, right_one=True, unsat=True, missing=True)
        yield "incomplete-rectangle", "control", spec, rectangular_product(**spec)
        for nonlinear in (True, False):
            spec = dict(variables=16, seed=977903 if nonlinear else 977921, nonlinear=nonlinear)
            yield "mixed-control" if nonlinear else "affine-control", "control", spec, random_nonlinear(**spec)

    elif experiment == "cones":
        for width, seed, first in ((4, 588197, False), (4, 588197, True), (5, 588203, False)):
            for unsat in (False, True):
                spec = dict(width=width, seed=seed, output_first=first, unsat=unsat)
                status = "UNSAT" if unsat else "SAT"
                name = f"bijective-{width}-{'output' if first else 'input'}-{status.lower()}"
                yield name, "bijection", dict(spec, expected=status), collision_cone(**spec)
        for target, status in ((15, "SAT"), (11, "UNSAT")):
            yield f"product-3x3-{target}", "product", dict(target=target, expected=status), multiplication_cone(target)
        spec = dict(variables=16, seed=588239, nonlinear=False)
        yield "affine-control", "control", dict(spec, expected="SAT"), random_nonlinear(**spec)
