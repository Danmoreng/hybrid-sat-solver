"""Compare multiplier reduction against exhaustive scalar assignments."""
from hashlib import sha256
from pathlib import Path
import random
import sys
import tempfile

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS / "bench"))
sys.path.insert(0, str(TOOLS))
from multiplier_polynomial import identity
from circuit import evaluate
from circuit_cases import Aag
from multiplier import read_multiplier, verify, verify_all


def expected(graph, width):
    for assignment in range(1 << (2 * width)):
        vector = [bool(assignment & (1 << index)) for index in range(2 * width)]
        output = sum(value << index for index, value in enumerate(evaluate(graph, vector)))
        if output != (assignment & ((1 << width) - 1)) * (assignment >> width):
            return "DIFFERENT"
    return "EQUIVALENT"


def check(path, width):
    graph = read_multiplier(path, width)
    expected_status = expected(graph, width)
    verdict = identity(graph, width)
    verdict.update(schema=1, width=width, source_sha256=sha256(path.read_bytes()).hexdigest())
    assert verdict["status"] == expected_status
    assert verify_all(graph, width) == (expected_status == "EQUIVALENT")
    assert verify(path, width, verdict) == expected_status
    for change in ({"source_sha256": "0" * 64}, {"assignment": -1},
                   {"status": "EQUIVALENT", "assignment": 0}):
        try:
            verify(path, width, dict(verdict, **change))
        except ValueError:
            continue
        raise AssertionError("accepted malformed multiplier verdict")
    assert identity(graph, width, max_work=0)["status"] == "UNKNOWN"
    assert identity(graph, width, max_terms=0)["status"] == "UNKNOWN"


def main():
    rng = random.Random(761802)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "multiplier.aag"
        multiply = Aag(2)
        multiply.write(path, [multiply.conjunction(2, 4), 0])
        check(path, 1)
        for case in range(64):
            width = 1 + case % 3
            circuit = Aag(2 * width)
            for _ in range(12):
                last = 2 * (circuit.inputs + len(circuit.definitions)) + 1
                circuit.conjunction(rng.randint(0, last), rng.randint(0, last))
            last = 2 * (circuit.inputs + len(circuit.definitions)) + 1
            circuit.write(path, [rng.randint(0, last) for _ in range(2 * width)])
            check(path, width)


if __name__ == "__main__":
    main()
