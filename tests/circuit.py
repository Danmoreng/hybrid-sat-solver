"""Exhaustive small encodings, parser regressions and independent miter proofs."""
import argparse
from itertools import product
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools/validate"), str(ROOT / "tools/bench")]
from circuit_cases import Aag, ordered_associativity
from circuit import (CNF, check_unsat, evaluate, query_value, read_aiger, read_view)
from model import read_formula, read_model

CADICAL = ROOT / ".deps/src/cadical/build/cadical"
DRAT = ROOT / ".deps/src/drat-trim/drat-trim"
CAKE = ROOT / ".deps/src/frat-xor/cake_xlrup/cake_xlrup"


def run(command, codes):
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert result.returncode in codes, (command, result.stdout, result.stderr)
    assert "Sanitizer" not in result.stderr and "runtime error:" not in result.stderr, result.stderr
    return result


def exhaustive(exe, tmp):
    rng = random.Random(746891)
    source = tmp / "sample.aag"
    count = 0
    for trial in range(36):
        net = Aag(3)
        signals = list(range(8))
        for gate in range(6):
            a, b, c = (rng.choice(signals) for _ in range(3))
            node = (net.conjunction, net.xor, net.mux)[gate % 3]
            output = node(a, b, c) if gate % 3 == 2 else node(a, b)
            signals += [output, output ^ 1]
        target = rng.sample(signals, 3)
        net.write(source, target)
        left = read_aiger(source)
        expected = [(0, trial % 2 == 0), (1, trial % 3 == 0)]
        modes = ("off", "hash", "rewrite", "sweep")
        for mode in modes:
            view, cnf, binary = (tmp / name for name in ("sample.hc", "sample.cnf", "sample.aig"))
            args = [exe, "--aiger", f"--copt={mode}", "--emit-view", view, "--emit-cnf", cnf,
                    "--emit-aig", binary]
            for index, bit in expected:
                args += ["--expect", f"{index}={int(bit)}"]
            result = run([*args, source], {10, 20})
            transformed = read_view(view)
            roundtrip = read_aiger(binary)
            for assignment in product((False, True), repeat=3):
                value = query_value(left, None, expected, [], assignment)
                assert evaluate(transformed, assignment) == evaluate(roundtrip, assignment) == [value]
                # Bind just the primary variables. Internal gate variables have to be consistent.
                variables, clauses = read_formula(cnf)
                check = CNF(variables)
                check.clauses = [lits for _, lits in clauses]
                check.clauses.extend((index if bit else -index,) for index, bit in enumerate(assignment, 1))
                sample = tmp / "bound.cnf"
                check.write(sample)
                assert run([CADICAL, "-q", sample], {10, 20}).returncode == (10 if value else 20)
                count += 1
            if result.returncode == 10:
                model = read_model(result.stdout.splitlines(), 3)
                assert query_value(left, None, expected, [], [model[i] for i in range(1, 4)])
    return count


def proofs(exe, tmp):
    ordered_associativity(tmp, 14, restriction=True)
    left, right = (tmp / name for name in ("left.aag", "right.aag"))
    view, cnf, proof = (tmp / name for name in ("query.hc", "query.cnf", "query.proof"))
    modes = ("off", "hash", "rewrite", "sweep")
    for mode in modes:
        result = run([exe, "--aiger", f"--copt={mode}", "--miter", right, "--assume", "1",
                      "--emit-view", view, "--emit-cnf", cnf, "--proof", proof, left], {20})
        args = argparse.Namespace(view=view, cnf=cnf, proof=proof, cadical=CADICAL,
                                  drat=DRAT, cake=CAKE, assume=[1])
        check_unsat(args, read_aiger(left), read_aiger(right), [], tmp)
        if mode == "sweep":
            assert "sweep_merges=0 " not in result.stderr, result.stderr
    # Changing the scope must invalidate the equivalence bridge.
    args.assume = []
    try:
        check_unsat(args, read_aiger(left), read_aiger(right), [], tmp)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted a proof outside its circuit query scope")
    result = run([exe, "--aiger", "--copt=sweep", "--miter", right, left], {10})
    model = read_model(result.stdout.splitlines(), 14)
    assert query_value(read_aiger(left), read_aiger(right), [], [], [model[i] for i in range(1, 15)])


def parser(exe, tmp):
    bad = ["aag 1 0 1 0 0\n", "aag 2 1 0 1 1 1\n", "aag 2 1 0 1 1\n2\n4\n4 4 2\n",
           "aag 3 1 0 1 1\n2\n6\n6 4 2\n", "aag 1 1 0 1 0\n2\n4\n",
           "aig 2 1 0 1 1\n4\n"]
    path = tmp / "malformed.aag"
    for case in bad:
        path.write_text(case)
        run([exe, "--aiger", "--expect", "0=1", path], {2})
    # The ASCII format permits sparse non-topological IDs and forward references.
    path.write_text("aag 8 2 0 1 2\n8\n2\n7\n6 16 8\n16 3 8\n")
    run([exe, "--aiger", "--expect", "0=1", path], {10})


def packed_cases(exe, tmp):
    # The only satisfying assignment in the free low byte is in the last 64-lane batch.
    net = Aag(20)
    output = 2
    for i in range(2, 9):
        output = net.conjunction(output, 2 * i)
    source, proof = tmp / "packed.aag", tmp / "packed.drat"
    net.write(source, [output])
    fixed = [lit for i in range(9, 21) for lit in ("--assume", str(-i))]
    args = [exe, "--aiger", "--expect", "0=1", "--proof", proof]
    result = run([*args, *fixed, source], {10})
    assert "batches=4 witness=1" in result.stderr
    model = read_model(result.stdout.splitlines(), 20)
    assert all(model[i] == (i <= 8) for i in range(1, 21))
    assert proof.read_bytes() == b""
    assert "batches=0 witness=0" in run([*args, source], {10}).stderr
    assert "packed_stats" not in run([*args, "--packed=off", *fixed, source], {10}).stderr
    failed = run([*args, *fixed, "--assume", "-1", source], {20})
    assert "witness=0" in failed.stderr and proof.stat().st_size > 0


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--candidate", type=Path, required=True)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory(prefix="sat-circuit-test-") as directory:
        temp = Path(directory)
        checks = exhaustive(args.candidate, temp)
        proofs(args.candidate, temp)
        packed_cases(args.candidate, temp)
        parser(args.candidate, temp)
        print(f"{checks} exhaustive assignment-to-CNF checks, checked miters and parser regressions passed.")
