"""Deterministic combinational circuits for source-pipeline comparisons and tests."""
from pathlib import Path
import random


class Aag:
    def __init__(self, inputs):
        self.inputs = inputs
        self.definitions = []

    def conjunction(self, left, right):
        self.definitions.append((left, right))
        return 2 * (self.inputs + len(self.definitions))

    def disjunction(self, left, right):
        return self.conjunction(left ^ 1, right ^ 1) ^ 1

    def xor(self, left, right):
        return self.disjunction(self.conjunction(left, right ^ 1),
                                self.conjunction(left ^ 1, right))

    def mux(self, select, then, otherwise):
        return self.disjunction(self.conjunction(select, then),
                                self.conjunction(select ^ 1, otherwise))

    def write(self, path, outputs):
        last = self.inputs + len(self.definitions)
        lines = [f"aag {last} {self.inputs} 0 {len(outputs)} {len(self.definitions)}"]
        lines.extend(str(2 * index) for index in range(1, self.inputs + 1))
        lines.extend(map(str, outputs))
        lines.extend(f"{2 * index} {a} {b}"
                     for index, (a, b) in enumerate(self.definitions, self.inputs + 1))
        path.write_text("\n".join(lines) + "\n", encoding="ascii")


def duplicate_query(directory, copies, seed):
    inputs = 12
    rng = random.Random(seed)
    args = [rng.randrange(2, 2 * inputs + 2) for _ in range(4)]
    def cone(net, swapped=False):
        return net.mux(args[0], net.xor(args[2], args[1]) if swapped else net.xor(args[1], args[2]),
                       net.conjunction(args[1], args[3]))
    left, right = Aag(inputs), Aag(inputs)
    out = cone(left)
    for index in range(copies - 1):
        out = left.disjunction(out, cone(left, index % 2))
    left.write(directory / "left.aag", [out])
    right.write(directory / "right.aag", [cone(right)])
    return {"miter": "right.aag"}


def adder(directory, width, mutant):
    def make(path, majority):
        net = Aag(2 * width)
        carry = 0
        outputs = []
        for index in range(width):
            a, b = (2 * (index + 1), 2 * (width + index + 1))
            propagate = net.xor(a, b)
            outputs.append(net.xor(propagate, carry))
            product = net.conjunction(a, b)
            if majority:
                carry = net.disjunction(product, net.conjunction(carry, net.disjunction(a, b)))
            else:
                carry = net.disjunction(product, net.conjunction(carry, propagate))
        if mutant and majority:
            outputs[width // 2] ^= 1
        net.write(path, [*outputs, carry])
    make(directory / "left.aag", False)
    make(directory / "right.aag", True)
    return {"miter": "right.aag"}


def ordered_associativity(directory, inputs, restriction=False):
    left, right = Aag(inputs), Aag(inputs)
    wires = list(range(2, 2 * inputs + 1, 2))
    a = wires[0]
    for lit in wires[1:]:
        a = left.conjunction(a, lit)
    b = wires[-1]
    for lit in reversed(wires[:-1]):
        b = right.conjunction(lit, b)
    left.write(directory / "left.aag", [a, 1 if restriction else a ^ 1])
    right.write(directory / "right.aag", [b, wires[0] if restriction else b ^ 1])
    return {"miter": "right.aag", "assume": [1] if restriction else []}


def mux(directory, satisfiable):
    net = Aag(4)
    xor = net.xor(2, 5)
    mux = net.mux(6, xor, 8)
    net.write(directory / "left.aag", [mux, mux ^ 1, xor])
    return {"expect": ["0=1", "1=0" if satisfiable else "1=1"],
            "assume": [3]}


def materialize(output):
    specs = [
        ("duplicate-1800", "duplicate_cones", {"copies": 1800, "seed": 685321}, duplicate_query),
        ("duplicate-6000", "duplicate_cones", {"copies": 6000, "seed": 685323}, duplicate_query),
        ("adder-equivalence", "arithmetic_miters", {"width": 18, "mutant": False}, adder),
        ("adder-counterexample", "arithmetic_miters", {"width": 18, "mutant": True}, adder),
        ("reassociated", "reconvergence", {"inputs": 22}, ordered_associativity),
        ("scoped-miter", "reconvergence", {"inputs": 14, "restriction": True}, ordered_associativity),
        ("mux-sat", "output_constraints", {"satisfiable": True}, mux),
        ("mux-unsat", "output_constraints", {"satisfiable": False}, mux),
    ]
    result = []
    for name, family, parameters, generate in specs:
        target = output / name
        target.mkdir(parents=True)
        query = generate(target, **parameters)
        result.append((name, family, parameters, target, query))
    return result
