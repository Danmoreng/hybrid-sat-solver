"""Exhaustively check signed counts, input bounds, and certified encoding bridges."""
import argparse
from itertools import product
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/validate"))
from cardinality import read_cardinality, satisfies
from circuit import evaluate, read_view
from model import read_model

MODES = ("sequential", "totalizer", "network", "bdd", "binary")
CADICAL = ROOT / ".deps/src/cadical/build/cadical"
DRAT = ROOT / ".deps/src/drat-trim/drat-trim"
CHECKER = ROOT / "tools/validate/cardinality.py"


def run(argv, codes):
    p = subprocess.run(argv, capture_output=True, text=True, timeout=10)
    assert p.returncode in codes and "Sanitizer" not in p.stderr and "runtime error:" not in p.stderr, (
        argv, p.returncode, p.stdout, p.stderr)
    return p


def exhaustive(exe, temp):
    rng = random.Random(793251)
    cases = [
        ("p card 4 1\n= 2 1 -1 2 2 -3 -3 4 0\n", []),
        ("p card 2 1\n= -9223372036854775808 1 -2 0\n", []),
        ("p card 2 1\n<= 9223372036854775807 1 -2 0\n", []),
        ("p card 0 2\n>= 0 0\n= 0 0\n", []),
        ("p card 0 1\n<= -1 0\n", []),
    ]
    for i in range(32):
        variables = 1 + i % 7
        rows = []
        for j in range(1 + i % 3):
            lits = [rng.choice((-1, 1)) * rng.randint(1, variables) for _ in range(rng.randrange(10))]
            rows.append(f"{rng.choice(('<=', '>=', '='))} {rng.randrange(-1, len(lits) + 2)} "
                        + " ".join(str(lit) for lit in [*lits, 0]))
        cases.append((f"p card {variables} {len(rows)}\n" + "\n".join(rows) + "\n",
                      [1] if i % 2 == 0 else []))
    count = 0
    for content, assumptions in cases:
        source = temp / "case.card"
        source.write_text(content)
        n, constraints = read_cardinality(source)
        constraints.extend(("=", 1, (lit,)) for lit in assumptions)
        truth = [(bits, satisfies(constraints, dict(enumerate(bits, 1))))
                 for bits in product((False, True), repeat=n)]
        expected = 10 if any(outcome for _, outcome in truth) else 20
        view, cnf = temp / "graph.hc", temp / "encoded.cnf"
        flags = ["--assume", str(assumptions[0])] if assumptions else []
        for mode in MODES:
            result = run([exe, "--card-input", f"--card={mode}", *flags, "--emit-view", view,
                          "--emit-cnf", cnf, source], {expected})
            graph = read_view(view)
            assert all(evaluate(graph, bits) == [outcome] for bits, outcome in truth)
            if expected == 10:
                assert satisfies(constraints, read_model(result.stdout.splitlines(), n))
            count += len(truth)
    return count


def proof_cases(exe, temp):
    source, view, cnf, proof = (temp / f"proof.{suffix}" for suffix in ("card", "hc", "cnf", "drat"))
    source.write_text("p card 5 2\n>= 3 1 -2 3 -4 5 0\n<= 2 1 -2 3 -4 5 0\n")
    for mode in MODES:
        run([exe, "--card-input", f"--card={mode}", "--emit-view", view, "--emit-cnf", cnf,
             "--proof", proof, source], {20})
        validator = [sys.executable, CHECKER, source, "--view", view, "--cnf", cnf,
                     "--proof", proof, "--cadical", CADICAL, "--drat", DRAT]
        run(validator, {0})
    source.write_text("p card 5 2\n>= 3 1 -2 3 -4 5 0\n<= 4 1 -2 3 -4 5 0\n")
    run(validator, {1})

    for text in ("p card 1 1\n= 0 1\n", "p card 1 1\n>= 0 2 0\n",
                 "p card 1 1\n>= 9223372036854775808 1 0\n", "p card 1 0\n= 1 1 0\n"):
        source.write_text(text)
        run([exe, "--card-input", source], {2})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sat-card-test-") as tmp:
        folder = Path(tmp)
        comparisons = exhaustive(args.candidate, folder)
        proof_cases(args.candidate, folder)
        print(f"{comparisons} exhaustive count-to-circuit comparisons and all five proof bridges passed.")
