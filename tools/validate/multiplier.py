"""Independent packed truth-table checker for an unsigned AIGER multiplier."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from circuit import evaluate, read_aiger


def read_multiplier(source, width):
    if not 1 <= width <= 8 or source.stat().st_size > 1024**2:
        raise ValueError("multiplier experiment exceeds supported source or width")
    graph = read_aiger(source)
    if len(graph.inputs) != 2 * width or len(graph.outputs) != 2 * width or len(graph.gates) > 2048:
        raise ValueError("unsupported full-width unsigned multiplier interface")
    return graph


def verify_all(graph, width):
    lanes = 1 << (2 * width)
    full = (1 << lanes) - 1
    values = {0: 0}
    for index, wire in enumerate(graph.inputs):
        step = 1 << index
        alternating = ((1 << step) - 1) << step
        values[wire] = (full // ((1 << (2 * step)) - 1)) * alternating

    def signal(wire):
        return values[wire & ~1] ^ (full if wire & 1 else 0)

    for wire, (_, (a, b)) in graph.gates.items():
        values[wire] = signal(a) & signal(b)
    operand_mask = (1 << width) - 1
    for bit, wire in enumerate(graph.outputs):
        plane = bytearray((lanes + 7) // 8)
        for assignment in range(lanes):
            product = (assignment & operand_mask) * (assignment >> width)
            plane[assignment // 8] |= ((product >> bit) & 1) << (assignment % 8)
        if signal(wire) != int.from_bytes(plane, "little"):
            return False
    return True


def verify(source, width, verdict):
    graph = read_multiplier(source, width)
    if (verdict["schema"] != 1 or verdict["width"] != width
            or verdict["source_sha256"] != sha256(source.read_bytes()).hexdigest()):
        raise ValueError("certificate source or interface mismatch")
    assignment = verdict["assignment"]
    if verdict["status"] == "EQUIVALENT" and assignment is None and verify_all(graph, width):
        return "EQUIVALENT"
    if (verdict["status"] == "DIFFERENT" and type(assignment) is int
            and 0 <= assignment < 1 << (2 * width)):
        bits = [bool(assignment & (1 << i)) for i in range(2 * width)]
        output = sum(value << i for i, value in enumerate(evaluate(graph, bits)))
        if output != (assignment & ((1 << width) - 1)) * (assignment >> width):
            return "DIFFERENT"
    raise ValueError("invalid multiplier verdict")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--verdict", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(f"s VERIFIED {verify(args.input, args.width, json.loads(args.verdict.read_text()))}")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"s REJECTED\nc {error}\n")


if __name__ == "__main__":
    main()
