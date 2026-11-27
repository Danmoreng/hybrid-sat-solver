"""Check a CNF miter certificate using source clauses and local weighted identities."""
from collections import Counter
from hashlib import sha256
from io import StringIO
from itertools import product

from arithmetic import cut_identity
from circuit import Graph, topological
from model import formula_rows


def signal(literal):
    return 2 * abs(literal) + (literal < 0)


def defining_clauses(op, out, a, b, c):
    if op == "and":
        return [(-out, a), (-out, b), (out, -a, -b)]
    if op == "maj":
        return [(-out, a, b), (-out, a, c), (-out, b, c),
                (out, -a, -b), (out, -a, -c), (out, -b, -c)]
    if op == "mux":
        return [(-a, -b, out), (-a, b, -out), (a, -c, out), (a, c, -out)]
    pins = (a, b, c) if c else (a, b)
    return [tuple(-pin if value else pin for pin, value in zip(pins, values, strict=True))
            + (-out if sum(values) % 2 == 0 else out,)
            for values in product((False, True), repeat=len(pins))]


def weighted_form(word, steps, graph, valid):
    modulus = 1 << len(word)
    weights = Counter()
    for i, literal in enumerate(word):
        weights[signal(literal)] += 1 << i
    for a, b, c, low, high in steps:
        if any(pin & ~1 not in valid for pin in (a, b, c, low, high)):
            raise ValueError("arithmetic step cites an undefined wire")
        weight = weights[low]
        carry_weight = 2 * weight % modulus
        if not weight or low // 2 == high // 2 or (weights[high] if high else 0) != carry_weight:
            raise ValueError("arithmetic step has invalid output coefficients")
        cut_identity(graph, (a, b, c), (low, high), modulo_two=not high)
        weights[low] = 0
        if high:
            weights[high] = 0
        for pin in (a, b, c):
            weights[pin] = (weights[pin] + weight) % modulus
    result = Counter()
    for pin, weight in weights.items():
        if pin & 1:
            result[0] += weight
            if pin >= 2:
                result[pin ^ 1] -= weight
        elif pin:
            result[pin] += weight
    return {pin: weight % modulus for pin, weight in result.items() if weight % modulus}


def difference(a, b):
    return min(abs(a), abs(b)), max(abs(a), abs(b)), (a < 0) ^ (b < 0)


def verify(original, proof):
    if proof.stat().st_size > 1024 * 1024:
        raise ValueError("CNF arithmetic witness exceeds size limit")
    source_bytes = original.read_bytes()
    clauses = formula_rows(StringIO(source_bytes.decode("ascii")))
    maximum, _ = next(clauses)
    if not 1 <= maximum <= 4096:
        raise ValueError("CNF arithmetic witness exceeds variable limit")
    source = {tuple(sorted(clause)) for _, clause in clauses}
    with proof.open(encoding="ascii") as body:
        if body.readline().split() != ["hybrid-arith-cnf", "1", sha256(source_bytes).hexdigest()]:
            raise ValueError("CNF arithmetic witness has a mismatched source hash")
        root, count = map(int, body.readline().split())
        if (root,) not in source or not 1 <= count <= maximum:
            raise ValueError("invalid asserted miter root or gate count")
        bindings, gates = {}, {}
        for _ in range(count):
            operation, *data = body.readline().split()
            out, a, b, c = map(int, data)
            pins = (a, b, c) if c else (a, b)
            ids = set(map(abs, (out, *pins)))
            if (operation not in ("and", "xor", "maj", "mux") or abs(out) in bindings
                    or len(ids) != 1 + len(pins) or not all(1 <= var <= maximum for var in ids)
                    or operation == "and" and c or operation in ("maj", "mux") and not c):
                raise ValueError("invalid gate binding")
            if any(tuple(sorted(clause)) not in source for clause in defining_clauses(operation, out, a, b, c)):
                raise ValueError("source lacks the clauses binding a miter gate")
            bindings[abs(out)] = operation, out, a, b, c
            gates[2 * abs(out)] = ((("not-" if out < 0 else "") + operation), list(map(signal, pins)))
        inputs = [2 * i for i in range(1, maximum + 1) if i not in bindings]
        _, valid = topological(inputs, gates)
        graph = Graph(inputs, [], gates)
        words, forms = [], []
        for _ in range(2):
            width, *word = map(int, body.readline().split())
            if not 1 <= width <= 32 or len(word) != width or any(not 0 < abs(lit) <= maximum for lit in word):
                raise ValueError("invalid miter word")
            steps = int(body.readline())
            if not 1 <= steps <= 6 * maximum:
                raise ValueError("invalid arithmetic step count")
            trace = [tuple(map(int, body.readline().split())) for _ in range(steps)]
            words.append(word)
            forms.append(weighted_form(word, trace, graph, valid))
        if body.read().strip() or len(words[0]) != len(words[1]) or forms[0] != forms[1]:
            raise ValueError("miter words have unequal reduced arithmetic forms")
    terms = []
    pending = [root]
    while pending:
        if len(terms) + len(pending) > len(words[0]):
            raise ValueError("miter has more output differences than the arithmetic witness")
        literal = pending.pop()
        operation, out, a, b, c = bindings[abs(literal)]
        if operation == "and" and out == -literal:
            pending.extend((-a, -b))
        elif operation == "xor" and not c:
            terms.append(difference(a, b if out == literal else -b))
        else:
            raise ValueError("asserted miter does not combine pairwise differences")
    if Counter(terms) != Counter(difference(a, b) for a, b in zip(*words, strict=True)):
        raise ValueError("miter output differences do not match the two proved words")
