"""Generate an independent dense-output control for recovered packed-gate benchmarks."""
import argparse
from itertools import combinations, product
from pathlib import Path
import random
import sys

from frobenius import record
from frobenius_fresh import permute_cnf
from run import ROOT, sha256

sys.path.insert(0, str(ROOT / "tools/validate"))
from circuit import CNF


def fingerprint(operations, output, primary_variables):
    width = len(primary_variables)
    count = 1 << width
    mask = (1 << count) - 1
    values = {}
    for bit, variable in enumerate(sorted(primary_variables)):
        stride = 1 << bit
        pattern = ((1 << stride) - 1) << stride
        size = stride * 2
        while size < count:
            pattern |= pattern << size
            size *= 2
        values[primary_variables.index(variable) + 1] = pattern
    for op, variable, pins in operations:
        a, b, c = (values[abs(lit)] ^ (mask if lit < 0 else 0) for lit in pins)
        if op == "majority":
            values[variable] = (a & b) | (a & c) | (b & c)
        elif op == "parity":
            values[variable] = a ^ b ^ c
        else:
            values[variable] = (a & b) | ((mask ^ a) & c)
    result = values[output]
    packed = result.to_bytes(count // 8, "little")
    checksum = 0xcbf29ce484222325
    for begin in range(0, len(packed), 8):
        word = int.from_bytes(packed[begin:begin + 8], "little")
        checksum = ((checksum ^ word) * 0x100000001b3) & ((1 << 64) - 1)
    return dict(begin=0, count=count, hits=result.bit_count(), checksum=str(checksum),
                input_order=",".join(map(str, sorted(primary_variables))))


def append_gate(formula, operations, op, pins):
    formula.variables += 1
    out = formula.variables
    operations.append((op, out, pins))
    a, b, c = pins
    if op == "majority":
        for left, right in combinations(pins, 2):
            formula.clauses.extend([(-out, left, right), (out, -left, -right)])
    elif op == "parity":
        for values in product((False, True), repeat=3):
            mismatch = tuple(-lit if value else lit for lit, value in zip(pins, values, strict=True))
            formula.clauses.append((*mismatch, out if sum(values) % 2 else -out))
    else:
        formula.clauses.extend([(-a, -b, out), (-a, b, -out), (a, -c, out), (a, c, -out)])
    return out


def add_and_anchors(formula, state):
    for a, b in zip(state[::2], state[1::2], strict=True):
        formula.variables += 1
        out = formula.variables
        formula.clauses.extend([(out, -a, -b), (-out, a), (-out, b)])


def generate_adder(output):
    width = 18
    formula = CNF(width)
    inputs = list(range(1, width + 1))
    add_and_anchors(formula, inputs)
    operations = []
    left, right = inputs[:8], inputs[8:16]
    carry, selector = inputs[-2:]
    for _ in range(256):
        sums, selected = [], []
        for a, b in zip(left, right, strict=True):
            pins = (a, b, carry)
            total = append_gate(formula, operations, "parity", pins)
            carry = append_gate(formula, operations, "majority", pins)
            sums.append(total)
            selected.append(append_gate(formula, operations, "mux", (selector, total, a)))
        left, right = sums, selected
    formula.clauses.append((carry,))
    source = output / "ripple-adder-mux.cnf"
    formula.write(source)
    return dict(id=source.stem, path=str(source), unpacked_sha256=sha256(source), primary_inputs=width,
                primary_variables=inputs, fingerprint=fingerprint(operations, carry, inputs))


def generate(output):
    output.mkdir(parents=True, exist_ok=True)
    rng = random.Random(760048)
    width = 18
    formula = CNF(width)
    state = list(range(1, width + 1))
    add_and_anchors(formula, state)
    operations = []
    for step in range(2048):
        slots = rng.sample(range(width), 4)
        a, b, c, selector = [state[i] * rng.choice((-1, 1)) for i in slots]
        maj = append_gate(formula, operations, "majority", (a, b, c))
        parity = append_gate(formula, operations, "parity", (b, c, selector))
        mux = append_gate(formula, operations, "mux", (selector, maj, parity))
        state[slots[step % 3]] = mux

    formula.clauses.append((mux,))
    source = output / "majority-xor3-mux.cnf"
    renamed = output / "majority-xor3-mux-renamed.cnf"
    formula.write(source)
    mapping = permute_cnf(source, renamed, 760049)
    topo = output / "majority-xor3-mux-topology-permuted.cnf"
    original_inputs = list(range(1, width + 1))
    permutation = original_inputs.copy()
    random.Random(760050).shuffle(permutation)
    topo_formula = CNF(formula.variables)
    topo_map = [0, *permutation, *range(width + 1, formula.variables + 1)]
    topo_formula.clauses = [tuple(topo_map[lit] if lit > 0 else -topo_map[-lit] for lit in clause)
                            for clause in formula.clauses]
    topo_formula.write(topo)
    cases = [
        dict(id=path.stem, path=str(path), unpacked_sha256=sha256(path), primary_inputs=width,
             primary_variables=variables, fingerprint=fingerprint(operations, mux, variables))
        for path, variables in ((source, original_inputs), (renamed, mapping[:width]), (topo, permutation))
    ]
    cases.append(generate_adder(output))
    record(output / "manifest.json", cases)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    generate(args.output)


if __name__ == "__main__":
    main()
