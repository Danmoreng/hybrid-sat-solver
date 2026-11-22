"""Compare XNF encodings with exhaustive source semantics and test proof rejection."""
import argparse
from itertools import product
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/validate"))
from circuit import evaluate, read_view
from xnf import read_xnf, replay, valid

CHECKER = ROOT / "tools/validate/xnf.py"
DRAT = ROOT / ".deps/src/drat-trim/drat-trim"
CAKE = ROOT / ".deps/src/frat-xor/cake_xlrup/cake_xlrup"


def run(args, expected):
    result = subprocess.run(args, capture_output=True, text=True, timeout=10)
    assert result.returncode == expected and "Sanitizer" not in result.stderr and "runtime error:" not in result.stderr, (
        args, result.stdout, result.stderr)
    return result


def semantics(exe, directory):
    rng = random.Random(429181)
    source, view, trace = (directory / name for name in ("random.xnf", "random.hc", "random.trace"))
    for index in range(36):
        variables = 1 + index % 6
        rows = []
        for _ in range(1 + index % 7):
            atoms = []
            for _ in range(rng.randrange(4)):
                sign = "-" if rng.randrange(2) else ""
                atoms.append(sign + "+".join(str(rng.randint(1, variables)) for _ in range(1 + rng.randrange(4))))
            rows.append(" ".join([*atoms, "0"]))
        source.write_text(f"p xnf {variables} {len(rows)}\n" + "\n".join(rows) + "\n")
        _, clauses = read_xnf(source)
        for mode in ("separate", "shared", "resolve"):
            options = ["--emit-xnf-trace", trace] if mode == "resolve" else []
            run([exe, "--xnf-input", f"--xnf={mode}", "--compile-only", "--emit-view", view, *options, source], 0)
            if mode == "resolve":
                replay(trace, clauses.copy())
            graph = read_view(view)
            for assignment in product((False, True), repeat=variables):
                assert evaluate(graph, assignment) == [valid(clauses, dict(enumerate(assignment, 1)))]


def proofs(exe, directory):
    source, view, trace, cnf, proof = (directory / f"query.{ext}" for ext in ("xnf", "hc", "trace", "cnf", "proof"))
    source.write_text("p xnf 5 3\n1+2 3+4+5 0\n-1+2 3+4+5 0\n-3+4+5 0\n")
    solve = [exe, "--xnf-input", "--xnf=resolve", "--emit-view", view, "--emit-cnf", cnf,
             "--emit-xnf-trace", trace, "--xor=pivot", "--proof-format=xor-binary", "--proof", proof]
    result = run([*solve, source], 20)
    assert "resolution_steps=0" not in result.stderr
    check = [sys.executable, CHECKER, source, "--mode", "resolve", "--view", view, "--cnf", cnf,
             "--proof", proof, "--trace", trace, "--drat", DRAT, "--cake", CAKE]
    run(check, 0)
    rows = trace.read_text().splitlines()
    a, b, _, other = rows[1].split()
    rows[1] = f"{a} {b} 99 {other}"
    trace.write_text("\n".join(rows) + "\n")
    run(check, 1)
    source.write_text("p xnf 3 2\n1+2 3 0\n-1+2 3 0\n")
    run([*solve, "--assume", "-3", source], 20)
    run([*check, "--assume", "-3"], 0)
    run(check, 1)
    for malformed in ("p xnf 2 2\n1 0\n", "p xnf 2 1\n1+ 0\n", "p xnf 2 1\n1+3 0\n",
                      "p xnf 2 1\n1 0 2\n", "p xnf 1 1\n-0 0\n"):
        source.write_text(malformed)
        run([exe, "--xnf-input", source], 2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sat-xnf-test-") as directory:
        path = Path(directory)
        semantics(args.candidate, path)
        proofs(args.candidate, path)
