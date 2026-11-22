"""Bounded polynomial identity test for full-width unsigned AIGER multipliers."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "validate"))
from multiplier import read_multiplier

MAX_TERMS = 32768
MAX_WORK = 1000000


class Limit(Exception):
    pass


def identity(graph, width, *, max_terms=MAX_TERMS, max_work=MAX_WORK):
    wires = {wire: 1 << i for i, wire in enumerate([*graph.inputs, *graph.gates])}
    buckets = [{} for _ in range(len(wires) + 1)]
    modulo_mask = (1 << (2 * width)) - 1
    live = peak = work = 0

    def add(mask, coefficient):
        nonlocal live, peak, work
        work += 1
        if work > max_work:
            raise Limit
        bucket = buckets[mask.bit_length()]
        before = bucket.get(mask, 0)
        after = (before + coefficient) & modulo_mask
        if after:
            bucket[mask] = after
            if not before:
                live += 1
                peak = max(peak, live)
                if live > max_terms:
                    raise Limit
        elif before:
            del bucket[mask]
            live -= 1

    def terms(lit):
        if lit < 2:
            return [(0, 1)] if lit else []
        monomial = wires[lit & ~1]
        return [(0, 1), (monomial, -1)] if lit & 1 else [(monomial, 1)]

    try:
        for bit, lit in enumerate(graph.outputs):
            for mask, coefficient in terms(lit):
                add(mask, coefficient << bit)
        for i, a in enumerate(graph.inputs[:width]):
            for j, b in enumerate(graph.inputs[width:]):
                add(wires[a] | wires[b], -(1 << (i + j)))
        for wire, (_, (left, right)) in reversed(graph.gates.items()):
            gate = wires[wire]
            bucket = buckets.pop()
            if bucket:
                expansion = [(a | b, ca * cb) for a, ca in terms(left) for b, cb in terms(right)]
                while bucket:
                    mask, coefficient = bucket.popitem()
                    live -= 1
                    for factors, scale in expansion:
                        add((mask ^ gate) | factors, coefficient * scale)
    except Limit:
        return {"status": "UNKNOWN", "work": work, "peak_terms": peak}
    # A minimal nonzero mask cannot contain another nonzero monomial.
    mismatch = min((mask for bucket in buckets for mask in bucket), default=None)
    status = "EQUIVALENT" if mismatch is None else "DIFFERENT"
    return {"status": status, "assignment": mismatch, "work": work, "peak_terms": peak}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        graph = read_multiplier(args.input, args.width)
        result = identity(graph, args.width)
        result.update(schema=1, width=args.width, source_sha256=sha256(args.input.read_bytes()).hexdigest())
        args.output.write_text(json.dumps(result) + "\n")
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
