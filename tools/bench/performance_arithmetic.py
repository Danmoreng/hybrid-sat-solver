"""Generate fixed unsigned Array/Wallace and ripple/prefix AIGER miters."""
import argparse
from pathlib import Path
import random
import sys

from performance import ORDER_SEED, ROOT, dump, sha256
sys.path.insert(0, str(ROOT / "tools/validate"))
from holdout_circuits import Bits
from validate.circuit import read_aiger


def add(net, a, b, c):
    pair = net.xor(a, b)
    low = net.xor(pair, c)
    high = net.disjunction(net.conjunction(a, b), net.conjunction(pair, c))
    return low, high


def row_adder(net, left, right):
    result, carry = [], 0
    for a, b in zip(left, right, strict=True):
        low, carry = add(net, a, b, carry)
        result.append(low)
    return result


def multiplier(width, wallace, mutation=None):
    net = Bits(2 * width)
    size = width * 2
    left = [2 * (i + 1) for i in range(width)]
    right = [2 * (width + i + 1) for i in range(width)]
    partial = [[net.conjunction(a, b) for a in left] for b in right]
    if wallace:
        columns = [[] for _ in range(size + 1)]
        for j, row in enumerate(partial):
            for i, value in enumerate(row):
                columns[i + j].append(value)
        while any(len(column) > 2 for column in columns[:size]):
            following = [[] for _ in range(size + 1)]
            for weight, column in enumerate(columns[:size]):
                for index in range(0, len(column) - 2, 3):
                    low, high = add(net, *column[index:index + 3])
                    following[weight].append(low)
                    following[weight + 1].append(high)
                following[weight].extend(column[len(column) // 3 * 3:])
            columns = following
        if mutation == "carries":
            i, j = width, width + 1
            columns[i][-1], columns[j][-1] = columns[j][-1], columns[i][-1]
        left_row, right_row = zip(*[(column + [0, 0])[:2] for column in columns[:size]], strict=True)
        result = row_adder(net, left_row, right_row)
    else:
        result = [0] * size
        for offset, row in enumerate(partial):
            aligned = [0] * offset + row + [0] * (size - offset - width)
            result = row_adder(net, result, aligned)
    if mutation == "one-pair":
        target = (0x51, 0xe3)
        guard = 1
        for operand, wires in zip(target, (left, right), strict=True):
            for i, wire in enumerate(wires):
                guard = net.conjunction(guard, wire ^ (1 ^ ((operand >> i) & 1)))
        result[width] = net.xor(result[width], guard)
    return net, result


def adder(width, prefix):
    net = Bits(width * 2)
    left = [2 * (i + 1) for i in range(width)]
    right = [2 * (width + i + 1) for i in range(width)]
    p = [net.xor(a, b) for a, b in zip(left, right, strict=True)]
    g = [net.conjunction(a, b) for a, b in zip(left, right, strict=True)]
    propagate = list(p)
    if prefix:
        for shift in (1 << i for i in range((width - 1).bit_length())):
            g, propagate = (
                [g[i] if i < shift else net.disjunction(g[i], net.conjunction(propagate[i], g[i - shift]))
                 for i in range(width)],
                [propagate[i] if i < shift else net.conjunction(propagate[i], propagate[i - shift])
                 for i in range(width)],
            )
    else:
        for i in range(1, width):
            g[i] = net.disjunction(g[i], net.conjunction(p[i], g[i - 1]))
    return net, [net.xor(a, b) for a, b in zip(p, [0, *g[:-1]], strict=True)] + g[-1:]


def packed(graph, columns, mask):
    table = {0: 0, **dict(zip(graph.inputs, columns, strict=True))}
    def at(lit):
        return table[lit & ~1] ^ (mask if lit & 1 else 0)
    for lhs, (_, (a, b)) in graph.gates.items():
        table[lhs] = at(a) & at(b)
    return [at(lit) for lit in graph.outputs]


def oracle(source, target, width, multiply, mutation):
    left, right = map(read_aiger, (source, target))
    if multiply:
        count = 1 << (2 * width)
        truth = (1 << count) - 1
        inputs = [truth // ((1 << (1 << i)) + 1) << (1 << i) for i in range(2 * width)]
        out_left, out_right = (packed(graph, inputs, truth) for graph in (left, right))
        reference = [bytearray(count // 8) for _ in out_left]
        for index in range(count):
            result = (index & ((1 << width) - 1)) * (index >> width)
            for bit, column in enumerate(reference):
                column[index // 8] |= ((result >> bit) & 1) << (index % 8)
        assert out_left == [int.from_bytes(row, "little") for row in reference]
        differences = 0
        for a, b in zip(out_left, out_right, strict=True):
            differences |= a ^ b
        assert bool(differences) == bool(mutation)
        if mutation == "one-pair":
            assert differences == 1 << (0x51 + (0xe3 << width))
        return dict(method="exhaustive-integer-reference", operands_tested=count,
                    differing_pairs=differences.bit_count())
    count = 1024
    rng = random.Random(5053 + width)
    mask = (1 << width) - 1
    samples = [(mask, mask), (mask, 1), (mask, 0), (0, 0)]
    samples += [(rng.getrandbits(width), rng.getrandbits(width)) for _ in range(count - len(samples))]
    input_words = [a | (b << width) for a, b in samples]
    inputs = [sum(((word >> i) & 1) << index for index, word in enumerate(input_words))
              for i in range(2 * width)]
    answers = [sum((((a + b) >> i) & 1) << index for index, (a, b) in enumerate(samples))
               for i in range(width + 1)]
    assert all(packed(graph, inputs, (1 << count) - 1) == answers for graph in (left, right))
    return dict(method="sampled-integer-reference", operands_tested=count, differing_pairs=0)


def materialize(output):
    output.mkdir(parents=True)
    specs = [("array-wallace-6", 6, True, None), ("array-wallace-8", 8, True, None),
             ("ripple-prefix-16", 16, False, None), ("ripple-prefix-32", 32, False, None),
             ("swapped-carries-6", 6, True, "carries"), ("one-operand-pair-8", 8, True, "one-pair")]
    cases = []
    for name, width, multiply, mutation in specs:
        folder = output / name
        folder.mkdir()
        source, target = folder / "left.aag", folder / "right.aag"
        generate = multiplier if multiply else adder
        net, outputs = generate(width, False)
        net.write(source, outputs)
        net, outputs = generate(width, True, mutation) if multiply else generate(width, True)
        net.write(target, outputs)
        checked = oracle(source, target, width, multiply, mutation)
        profiles = ["frozen", "candidate", "candidate-off", "abc"]
        if multiply:
            profiles.append("polynomial")
        repeats = 3 if multiply and not mutation else 11
        cases.append(dict(id=name, family="multiply" if multiply else "add", width=width,
                          status="SAT" if mutation else "UNSAT", repeats=repeats, profiles=profiles, oracle=checked,
                          files={key: {"path": str(path.relative_to(output)), "sha256": sha256(path)}
                                 for key, path in (("source", source), ("miter", target))},
                          query={"miter": target.name}))
    profiles = {
        "frozen": {"backend": "rewrite", "baseline": True},
        "candidate-off": {"backend": "rewrite"},
        "candidate": {"backend": "rewrite", "options": {"arithmetic": True}},
        "abc": {"backend": "abc", "baseline": True},
        "polynomial": {"backend": "polynomial"},
    }
    dump(output / "manifest.json", dict(format="aiger", order_seed=ORDER_SEED + 13, cases=cases,
                                       profiles=profiles, limits={"solver_wall_seconds": 30,
                                                                  "checker_wall_seconds": 60},
                                       core_seconds=30 * sum(c["repeats"] * len(c["profiles"]) for c in cases)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    materialize(parser.parse_args().output)
