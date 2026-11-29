"""Materialize benchmark CNF and paired native XOR inputs with reproducible hashes."""
import argparse
from itertools import combinations, product
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import ROOT, capture, sha256


def pigeonhole(holes):
    rows = [list(range(first, first + holes))
            for first in range(1, holes * (holes + 1), holes)]
    return rows + [[-left, -right] for column in zip(*rows) for left, right in combinations(column, 2)]


def encode(variables, clauses, xors=()):
    def row(literals):
        return "".join(f"{literal} " for literal in literals) + "0\n"

    return (f"p cnf {variables} {len(clauses) + len(xors)}\n"
            + "".join(row(clause) for clause in clauses)
            + "".join("x " + row(values if rhs else [-values[0], *values[1:]]) for values, rhs in xors))


def tseitin(spec):
    size = spec["vertices"]
    if size < 6 or size % 2:
        raise ValueError("Tseitin fixture needs an even cycle of at least six vertices")
    rng = random.Random(spec["seed"])
    cycle = {tuple(sorted((index, (index + 1) % size))) for index in range(size)}
    order = list(range(size))
    while True:
        rng.shuffle(order)
        matching = {tuple(sorted(pair)) for pair in zip(order[::2], order[1::2])}
        if not cycle & matching:
            break
    edges = sorted(cycle | matching)
    rows = [[] for _ in range(size)]
    for var, (left, right) in enumerate(edges, 1):
        rows[left].append(var)
        rows[right].append(var)
    variables = len(edges)
    guarded = spec.get("guarded", False)
    target = int(guarded or not spec["sat"])
    charges = [rng.randrange(2) for _ in rows]
    charges[-1] ^= (sum(charges) % 2) ^ target
    clauses = []
    if guarded:
        guards = list(range(variables + 1, variables + 4))
        variables += len(guards)
        rows[0].extend(guards)
        # CNF selects one of the assignments with the opposite guard parity.
        # The SAT variant also admits one compatible guard assignment.
        assignments = [bits for bits in product((0, 1), repeat=len(guards)) if sum(bits) % 2 != target]
        if spec["sat"]:
            assignments.append((1, 0, 0))
        selectors = []
        for values in assignments:
            variables += 1
            selectors.append(variables)
            clauses.extend([-variables, var if value else -var] for var, value in zip(guards, values))
        clauses.append(selectors)
    return variables, clauses, list(zip(rows, charges))


def planted_clauses(rng, available, witness, count):
    clauses = []
    while len(clauses) < count:
        ids = rng.sample(available, 3)
        literals = [value if rng.randrange(2) else -value for value in ids]
        if any(witness[abs(literal)] == (literal > 0) for literal in literals):
            clauses.append(literals)
    return clauses


def component_case(spec):
    kind = spec["kind"]
    count = spec["count"]
    clauses, xors = [], []
    if kind == "parts":
        if spec["style"] == "two-sat":
            width = 14
            block = [[-i, i + 1] for i in range(1, width)] + [[width, 1]]
        elif spec["style"] == "horn":
            width = 10
            block = [[1], [2]] + [[-i, -(i + 1), i + 2] for i in range(1, width - 1)]
        else:
            width = 8
            block = [[1, 2, 3], [-1, -2, 4], [-3, 5, 6], [-4, -6, 7], [-5, 8, -6]]
        for part in range(count):
            clauses.extend([part * width + abs(lit) if lit > 0 else -(part * width + abs(lit))
                            for lit in clause] for clause in block)
    elif kind == "affine-parts":
        width = spec["variables"]
        rng = random.Random(spec["seed"])
        for part in range(count):
            support = range(part * width + 1, (part + 1) * width + 1)
            planted = {var: rng.randrange(2) for var in support}
            block = []
            for _ in range(spec["rows"]):
                selected = sorted(rng.sample(support, 5))
                block.append((selected, sum(planted[var] for var in selected) % 2))
            if spec["contradiction"] and part == count - 1:
                lhs, rhs = block[-1]
                block.append((lhs, rhs ^ 1))
            xors.extend(block)
    else:
        width = 3
        for i in range(0, count * width, width):
            xors.append(([i + 1, i + 2, i + 3], 1))
            clauses.extend([[i + 1], [i + 2], [i + 3 if i % 6 == 0 else -(i + 3)]])
    return count * width, clauses, xors


def separator_case(spec):
    clauses, equations = [], []
    variables = 1
    for index, sign in enumerate((1, -1)):
        split = spec["kind"] == "gated-components"
        branch = "negative" if sign > 0 else "positive"
        sat = (spec["sat_branch"] == branch) if split else (spec["sat"] or index == 0)
        size, _, xors = tseitin(dict(vertices=spec["vertices"], seed=spec["seed"] + index, sat=sat))
        rows = [([variables + var for var in ids], rhs) for ids, rhs in xors]
        variables += size
        if split:
            for ids, rhs in rows:
                clauses.extend([sign, *[-var if bit else var for var, bit in zip(ids, bits)]]
                               for bits in product((0, 1), repeat=len(ids)) if sum(bits) % 2 != rhs)
        else:
            rows[0][0].append(1)
            equations.extend(rows)
    return variables, clauses, equations


def cached_parts(spec):
    width = 12
    clauses, equations = [], []
    available = list(range(1, width + 1))
    for index in range(spec["count"]):
        pattern = spec["pattern"]
        rng = random.Random(spec["seed"] + (index if pattern == "distinct" else 0))
        witness = [False] + [rng.randrange(2) for _ in available]
        block = planted_clauses(rng, available, witness, 37)
        anchor = 1 if witness[1] else -1
        altered = pattern == "altered" and index + 1 == spec["count"]
        block.extend([[anchor], [-anchor if altered else anchor]])
        if pattern == "reordered":
            random.Random(spec["seed"] + index * 37 + 10000).shuffle(block)
        offset = index * width
        clauses.extend([offset + lit if lit > 0 else lit - offset for lit in row] for row in block)
        if spec.get("native", False):
            for support in ([1, 2, 3, 4], [5, 6, 7, 8]):
                equations.append(([offset + var for var in support], sum(witness[var] for var in support) % 2))
    return width * spec["count"], clauses, equations


def frontier_path(spec):
    stages = spec["stages"]
    grouped = spec.get("grouped", False)

    def wires(stage):
        return tuple(1 + stage + bit * (stages + 1) if grouped else 1 + 3 * stage + bit for bit in range(3))

    clauses = [[wires(0)[1]]]
    equations = []
    for i in range(stages):
        a, b, c = wires(i)
        x, y, z = wires(i + 1)
        for values in product((False, True), repeat=4):
            av, bv, cv, xv = values
            if xv != (bv ^ (av and cv)):
                clauses.append([-var if bit else var for var, bit in zip((a, b, c, x), values)])
        equations.extend([([c, y], 0), ([a, z], 0)])

    def advance(value):
        a, b, c = (bool(value & (1 << bit)) for bit in range(3))
        return (b ^ (a and c)) | (c << 1) | (a << 2)

    reachable = {value for value in range(8) if value & 2}
    for _ in range(stages):
        reachable = {advance(state) for state in reachable}
    target = min(reachable if spec["sat"] else set(range(8)) - reachable)
    clauses.extend([[var if target & (1 << bit) else -var] for bit, var in enumerate(wires(stages))])
    return 3 * (stages + 1), clauses, equations


def symmetry_guard(spec):
    variables, _, equations = tseitin(spec)
    a, b = variables + 1, variables + 2
    core = [[-var if bit else var for var, bit in zip(ids, bits)]
            for ids, rhs in equations for bits in product((0, 1), repeat=len(ids)) if sum(bits) % 2 != rhs]
    second = [row.copy() for row in core]
    if spec.get("broken", False):
        first_literal = second[0][0]
        substitute = next(var for var in range(1, variables + 1) if var not in map(abs, second[0]))
        second[0][0] = substitute if first_literal > 0 else -substitute
    clauses = [[a, b], [-a, -b]] + [[-a, *row] for row in core] + [[-b, *row] for row in second]
    if spec.get("signed", False):
        clauses = [[-lit if abs(lit) == b else lit for lit in row] for row in clauses]
    return b, clauses


def abstraction_noise(spec):
    n = spec["variables"]
    core = spec["core"]
    clauses, equations = [], []
    if core.startswith("php"):
        clauses = pigeonhole(int(core[-1]))
    elif core == "native":
        equations = [([1, 2, 3, 4], 0), ([1, 2, 3, 4], 1)]
    else:
        units = 9 if core.startswith("refine") else 2
        clauses = [[-var] for var in range(1, units + 1)]
        if core.startswith("refine"):
            clauses.append(list(range(1, 10 if core.endswith("unsat") else 11)))
        if core == "many":
            clauses.extend(list(range(11 + 9 * i, 20 + 9 * i)) for i in range(640))
    rng = random.Random(spec["seed"])
    available = range(5800 if core == "many" else 80, n + 1)
    for _ in range(spec["noise"]):
        support = rng.sample(available, 10)
        row = [-support[0], *[var if rng.randrange(2) else -var for var in support[1:]]]
        if spec.get("attached", False):
            row.append(1)
        clauses.append(row)
    return n, clauses, equations


def padded_3cnf(spec):
    variables, _, equations = tseitin(dict(spec, sat=False))
    clauses = [[-var if bit else var for var, bit in zip(ids, bits)]
               for ids, rhs in equations for bits in product((0, 1), repeat=3) if sum(bits) % 2 != rhs]
    rng = random.Random(spec["seed"] + 1)
    witness = [False] + [rng.randrange(2) for _ in range(variables)]
    clauses.extend(planted_clauses(rng, range(1, variables + 1), witness, spec["cap"] - len(clauses)))
    return variables, clauses


def affine_fixture(spec):
    rng = random.Random(spec["seed"])
    n, free = spec["variables"], spec["free"]
    values = {v: rng.getrandbits(1) for v in range(1, n + 1)}
    equations = []
    for v in range(free + 1, n + 1):
        pins = [v, *rng.sample(range(1, v), min(2, v - 1))]
        equations.append((pins, sum(values[p] for p in pins) % 2))
    if spec["expected"] == "UNSAT" and not spec.get("block_projection"):
        support, rhs = set(), 1
        for pins, bit in rng.sample(equations, 7 if spec.get("native") else 2):
            support.symmetric_difference_update(pins)
            rhs ^= bit
        equations.append((sorted(support), rhs))
    rng.shuffle(equations)
    signed = []
    for pins, rhs in equations:
        pins = list(pins)
        rng.shuffle(pins)
        if rng.getrandbits(1):
            pins[0] = -pins[0]
            rhs ^= 1
        signed.append((pins, rhs))
    clauses = []
    if spec.get("mixed"):
        clauses.append([v if values[v] else -v for v in (1, 2, 3)])
    clauses.extend(planted_clauses(rng, range(1, n + 1), values, spec.get("mixed_clauses", 0)))
    if spec.get("block_projection"):
        clauses.extend([-v if bit else v for v, bit in enumerate(bits, 1)]
                       for bits in product((False, True), repeat=free))
    if not spec.get("native"):
        for pins, rhs in signed:
            for bits in product((0, 1), repeat=len(pins)):
                if sum(bits) % 2 != rhs:
                    clauses.append([-var if b else var for var, b in zip(pins, bits)])
        signed = []
    return n, clauses, signed


def native_ripple_fixture(spec):
    width, left, right = spec["width"], spec["left"], spec["right"]
    a = range(1, width + 1)
    b = range(width + 1, 2 * width + 1)
    carry = range(2 * width + 1, 3 * width + 2)
    sums = range(3 * width + 2, 4 * width + 2)
    total = left + right
    clauses = [[-carry[0]]]
    rows = []
    for bit, (aa, bb, cin, cout, out) in enumerate(zip(a, b, carry[:-1], carry[1:], sums, strict=True)):
        for first, second in combinations((aa, bb, cin), 2):
            clauses.extend(([-first, -second, cout], [first, second, -cout]))
        rows.append(([aa, bb, cin, out], 0))
        clauses.append([out if total & (1 << bit) else -out])
        if bit < spec["input_relations"]:
            rows.append(([aa, bb], ((left ^ right) >> bit) & 1))
    clauses.append([carry[-1] if total >> width else -carry[-1]])
    return sums[-1], clauses, rows


def deletion_backdoor_fixture(spec):
    width = spec["width"]
    variables = width
    clauses = []

    def fresh(count):
        nonlocal variables
        result = list(range(variables + 1, variables + count + 1))
        variables += count
        return result

    if spec["class"] == "none":
        clauses.extend(fresh(3) for _ in range(8))
    else:
        horn = spec["class"] == "horn"
        for bit in range(1, width + 1):
            for _ in range(max(7, spec["cells"] // max(1, width))):
                cell = fresh(1 if horn else 2)
                clauses.append([bit, *cell])
        if horn:
            clauses.extend([-var for var in fresh(4)] for _ in range(8))
        else:
            clauses.extend(fresh(2) for _ in range(8))
        for mask in range(1 << width):
            guard = [-bit if mask & (1 << (bit - 1)) else bit for bit in range(1, width + 1)]
            var, = fresh(1)
            clauses.append([*guard, var])
            if mask != spec["open_leaf"]:
                clauses.append([*guard, -var])
    padding = fresh(spec["cells"] + 1)
    clauses.extend([-left, right] for left, right in zip(padding, padding[1:]))
    rng = random.Random(spec["seed"])
    mapping = rng.sample(range(1, variables + 1), variables)
    labeled = [[mapping[abs(lit) - 1] * (1 if lit > 0 else -1) for lit in row] for row in clauses]
    rng.shuffle(labeled)
    for row in labeled:
        rng.shuffle(row)
    return variables, labeled


def nested_guards(spec):
    clauses = []
    paths = ((-1,), (1, -2), (1, 2, -3), (1, 2, 3))
    for index, scope in enumerate(paths):
        guard = [-lit for lit in scope]
        a, b = 4 + 2 * index, 5 + 2 * index
        core = [[*guard, a], [*guard, b]]
        if index != spec["sat_leaf"]:
            core.append([*guard, -a])
        clauses.extend(core * spec["size"])
    rng = random.Random(spec["seed"])
    variables = 11
    labels = rng.sample(range(1, variables + 1), variables)
    return variables, [[labels[abs(lit) - 1] * (1 if lit > 0 else -1) for lit in row] for row in clauses]


def cube_guarded(spec):
    variables = 2
    clauses = []
    for mask in range(4):
        guards = [-var if mask & (1 << (var - 1)) else var for var in (1, 2)]
        size, _, equations = tseitin(dict(vertices=spec["vertices"], seed=spec["seed"] + mask,
                                         sat=mask == spec["sat_cube"]))
        for ids, rhs in equations:
            clauses.extend([*guards, *[-(variables + var) if bit else variables + var for var, bit in zip(ids, bits)]]
                           for bits in product((0, 1), repeat=len(ids)) if sum(bits) % 2 != rhs)
        variables += size
    return variables, clauses


def failed_chain(spec):
    traps, depth = spec["traps"], spec["depth"]
    clauses = []
    switches = list(range(1, traps + 1))
    for index, guard in enumerate(switches):
        chain = list(range(traps + 1 + index * depth, traps + 1 + (index + 1) * depth))
        clauses.append([-guard, chain[0]])
        clauses.extend([-a, b] for a, b in zip(chain, chain[1:]))
        clauses.append([-chain[0], -chain[-1]])
    n = traps * (depth + 1)
    if spec["sat"]:
        n += 1
        switches.append(n)
    clauses.append(switches)
    return n, clauses


def oversized_cycle(spec):
    variables = spec["variables"]
    rows = [([var, var + 1], 0) for var in range(1, variables)]
    rows.append(([1, variables], not spec["sat"]))
    return variables, [], rows


def generate_case(spec):
    kind = spec["kind"]
    variables = spec.get("variables")
    clauses = []
    xors = []
    if kind == "literal":
        clauses = spec["clauses"]
    elif kind == "pigeonhole":
        holes = spec["holes"]
        variables = holes * (holes + 1)
        clauses = pigeonhole(holes)
    elif kind == "tseitin":
        variables, clauses, xors = tseitin(spec)
    elif kind == "oversized-parity":
        variables, clauses, xors = tseitin(spec)
        rng = random.Random(spec["seed"] + 1)
        previous = 1
        for _ in range(spec["attachment"]):
            variables += 1
            xors.append(([previous, variables], rng.randrange(2)))
            previous = variables
    elif kind == "oversized-cycle":
        variables, clauses, xors = oversized_cycle(spec)
    elif kind in {"parts", "affine-parts", "entangled"}:
        variables, clauses, xors = component_case(spec)
    elif kind in {"gated-components", "affine-interface"}:
        variables, clauses, xors = separator_case(spec)
    elif kind == "cached-parts":
        variables, clauses, xors = cached_parts(spec)
    elif kind == "frontier-path":
        variables, clauses, xors = frontier_path(spec)
    elif kind == "symmetry-guard":
        variables, clauses = symmetry_guard(spec)
    elif kind == "abstraction-noise":
        variables, clauses, xors = abstraction_noise(spec)
    elif kind == "padded-3cnf":
        variables, clauses = padded_3cnf(spec)
    elif kind == "cube-guarded":
        variables, clauses = cube_guarded(spec)
    elif kind == "failed-chain":
        variables, clauses = failed_chain(spec)
    elif kind in {"planted", "parity", "mixed"}:
        rng = random.Random(spec["seed"])
        witness = [None] + [rng.randrange(2) for _ in range(variables)]
        available = range(1, variables + 1)
        if kind == "planted":
            clauses = planted_clauses(rng, available, witness, spec["count"])
        else:
            # Each pair of these three rows shares one variable. Their XOR has width six.
            core = rng.sample(available, 9)
            xor_ids = [tuple(sorted(core[index] for index in row))
                       for row in ((0, 1, 3, 4), (0, 2, 5, 6), (1, 2, 7, 8))]
            while len(xor_ids) < spec["count"]:
                ids = tuple(sorted(rng.sample(available, spec["width"])))
                if ids not in xor_ids:
                    xor_ids.append(ids)
            xors = [(list(ids), sum(witness[index] for index in ids) % 2) for ids in xor_ids]
            if kind == "mixed":
                clauses = planted_clauses(rng, available, witness, spec["clauses"])
            if spec["contradiction"]:
                support = sorted(set(xor_ids[0]) ^ set(xor_ids[1]) ^ set(xor_ids[2]))
                xors.append((support, 1 ^ xors[0][1] ^ xors[1][1] ^ xors[2][1]))
    else:
        raise ValueError(f"unsupported generator {kind}")
    cnf = clauses + [[index if value == 0 else -index for index, value in zip(ids, values)]
                     for ids, rhs in xors for values in product((0, 1), repeat=len(ids))
                     if sum(values) % 2 != rhs]
    return encode(variables, cnf), encode(variables, clauses, xors) if xors else None


def materialize(output):
    output.mkdir(parents=True, exist_ok=True)
    commit = capture(["git", "rev-parse", "HEAD"])
    sources = {suite: json.loads((ROOT / f"benchmarks/{suite}.json").read_text())
               for suite in ("smoke", "gauss", "xor", "components", "policy", "proof-policy", "pivot", "xor-split",
                             "separator", "component-cache", "frontier", "symmetry", "abstraction",
                             "algebraic-branching", "local-search", "local-search-gate", "cube-and-conquer",
                             "failed-literal")}
    sources["gauss"] = [sources["gauss"]]
    rows = {name: [] for suite in sources for name in (suite, suite + "-native")}
    for suite_name, spec in ((suite, case) for suite, cases in sources.items() for case in cases):
        instance = spec["id"]
        source = output / f"{instance}.source.json"
        source.write_text(json.dumps(spec, sort_keys=True, indent=2) + "\n", encoding="ascii")
        cnf, native = generate_case(spec)
        for suite, kind, contents in ((suite_name, "cnf", cnf), (suite_name + "-native", "xnf", native)):
            if contents is None:
                continue
            path = output / f"{instance}.{kind}"
            path.write_text(contents, encoding="ascii")
            instance_row = {
                "instance_id": instance, "sha256": sha256(path), "source_family": spec["family"],
                "format": kind, "path": path.name, "semantic_parameters": spec,
                "source_url": None, "split": "development_holdout" if suite_name == "xor" else suite_name,
                "encoding_commit": commit, "original_source_path": source.name,
                "original_source_sha256": sha256(source), "generator_commit": commit,
                "generator_sha256": sha256(Path(__file__)), "generator_seed": spec.get("seed"),
            }
            if "expected_status" in spec:
                instance_row["expected_status"] = spec["expected_status"]
            rows[suite].append(instance_row)
    for suite, instances in rows.items():
        manifest = {
            "suite": suite, "exact_tweet_reproduction": False,
            "timing_regime": "identical_cnf_end_to_end" if not suite.endswith("-native") else "native_xor_file_end_to_end",
            "instances": instances,
        }
        path = output / f"{suite}.json"
        path.write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"{path} · {len(instances)} instances")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build/benchmarks")
    materialize(parser.parse_args().output)
