"""Check local weighted identities and exact addition on original AIGER graphs."""
from collections import Counter
from functools import cache
from hashlib import sha256


def cut_identity(graph, args, outputs, modulo_two=False):
    leaves = sorted({x & ~1 for x in args if x >= 2})
    lanes = 1 << len(leaves)
    mask = (1 << lanes) - 1
    table = {0: 0}
    remaining = 64
    for position, leaf in enumerate(leaves):
        table[leaf] = sum(((i >> position) & 1) << i for i in range(lanes))

    def visit(lit):
        nonlocal remaining
        wire = lit & ~1
        if wire not in table:
            if not remaining or wire not in graph.gates:
                raise ValueError("arithmetic step escapes its stated local cut")
            remaining -= 1
            operation, pins = graph.gates[wire]
            op = operation.removeprefix("not-")
            a, b, *tail = map(visit, pins)
            if op == "and":
                value = a & b
            elif op == "xor":
                value = a ^ b ^ (tail[0] if tail else 0)
            elif op == "maj":
                value = (a & b) | ((a | b) & tail[0])
            elif op == "mux":
                value = (a & b) | (~a & tail[0])
            else:
                raise ValueError("unknown arithmetic gate")
            table[wire] = value ^ (mask if op != operation else 0)
        return table[wire] ^ (mask if lit & 1 else 0)

    low, high = map(visit, outputs)
    inputs = list(map(visit, args))
    for lane in range(lanes):
        expected = sum((v >> lane) & 1 for v in inputs)
        if modulo_two:
            expected %= 2
        if expected != ((low >> lane) & 1) + 2 * ((high >> lane) & 1):
            raise ValueError("local sum and carry identity fails")


def multiplier(graph, steps, width):
    modulus = 1 << (2 * width)
    expected = {(a, b): 1 << (i + j) for i, a in enumerate(graph.inputs[:width])
                for j, b in enumerate(graph.inputs[width:])}
    signal_ids = {0, *graph.inputs, *graph.gates}
    weights = Counter()
    for i, pin in enumerate(graph.outputs):
        weights[pin] += 1 << i
    for a, b, c, low, high in steps:
        args = a, b, c
        if (any(lit & ~1 not in signal_ids for lit in (*args, low, high))
                or low // 2 == high // 2 or not weights[low] or weights[high] != 2 * weights[low] % modulus):
            raise ValueError("invalid arithmetic step or coefficient")
        cut_identity(graph, args, (low, high))
        coefficient = weights.pop(low)
        weights.pop(high, None)
        for pin in args:
            weights[pin] = (weights[pin] + coefficient) % modulus
    partials = Counter()
    for wire, coefficient in weights.items():
        if not wire or not coefficient:
            continue
        if wire not in graph.gates:
            raise ValueError("arithmetic remainder is outside direct partial products")
        _, (a, b) = graph.gates[wire]
        if (b, a) in expected:
            a, b = b, a
        if (a, b) not in expected:
            raise ValueError("partial product uses the wrong original input positions")
        partials[a, b] = (partials[a, b] + coefficient) % modulus
    if partials != expected:
        raise ValueError("incomplete full-width multiplication identity")


def addition(left, right, width):
    # Interpret each AIG under a fixed interleaved primary input order. Every
    # reduced decision node is canonical, so output equality includes all inputs.
    nodes = [(2 * width, 0, 0), (2 * width, 1, 1)]
    unique = {}
    remaining = 500_000

    def node(var, lo, hi):
        if lo == hi:
            return lo
        key = var, lo, hi
        if key not in unique:
            if len(nodes) >= 32_768:
                raise ValueError("addition certificate exceeds the decision diagram budget")
            unique[key] = len(nodes)
            nodes.append(key)
        return unique[key]

    @cache
    def complement(index):
        if index < 2:
            return index ^ 1
        var, lo, hi = nodes[index]
        return node(var, complement(lo), complement(hi))

    @cache
    def conjunction(a, b):
        nonlocal remaining
        if not remaining:
            raise ValueError("addition certificate exceeds the apply budget")
        remaining -= 1
        if a == b or b == 1 or a == 0:
            return a
        if a == 1 or b == 0:
            return b
        av, al, ah = nodes[a]
        bv, bl, bh = nodes[b]
        var = min(av, bv)
        if av != var:
            al = ah = a
        if bv != var:
            bl = bh = b
        return node(var, conjunction(al, bl), conjunction(ah, bh))

    columns = [node(i, 0, 1) for i in range(2 * width)]
    inputs = [*columns[::2], *columns[1::2]]

    def outputs(graph):
        values = {0: 0, **dict(zip(graph.inputs, inputs, strict=True))}

        def visit(lit):
            value = values[lit & ~1]
            return complement(value) if lit & 1 else value

        for gate, (_, (a, b)) in graph.gates.items():
            values[gate] = conjunction(visit(a), visit(b))
        return [visit(lit) for lit in graph.outputs]

    if outputs(left) != outputs(right):
        raise ValueError("the full adder interfaces have different Boolean functions")


def verify(path, sources, graphs):
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("arithmetic certificate exceeds size limit")
    with path.open("r", encoding="ascii") as stream:
        marker, version, kind, size, first, second = stream.readline().split()
        if (marker, version) != ("arithmetic", "1") or [first, second] != [
                sha256(source).hexdigest() for source in sources]:
            raise ValueError("arithmetic certificate source hash or version mismatch")
        width = int(size)
        if not 2 <= width <= (16 if kind == "multiply" else 63):
            raise ValueError("invalid arithmetic width")
        outputs = 2 * width if kind == "multiply" else width + 1
        if any(len(g.inputs) != 2 * width or len(g.outputs) != outputs or len(g.gates) > 12_000
               for g in graphs):
            raise ValueError("arithmetic certificate interface mismatch")
        for graph in graphs:
            count = int(stream.readline())
            if not 0 <= count <= 40_000 or kind == "add" and count:
                raise ValueError("arithmetic step count exceeds limits")
            steps = (tuple(map(int, stream.readline().split())) for _ in range(count))
            if kind == "multiply":
                multiplier(graph, steps, width)
        if kind == "add":
            addition(*graphs, width)
        elif kind != "multiply":
            raise ValueError("unknown arithmetic certificate identity")
        if stream.read().strip():
            raise ValueError("trailing arithmetic certificate content")
