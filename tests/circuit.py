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
from certificates import check_unsat_proof
from model import read_formula, read_model, verify
from performance_arithmetic import adder, multiplier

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

    # The timed path chooses values for unused inputs after measuring output support.
    timed = run([*args, "--packed=timed", source], {10})
    assert "stop=hit support=8 free_inputs=8" in timed.stderr
    assert all(read_model(timed.stdout.splitlines(), 20)[i] for i in range(1, 9))
    for kernel in ("wide", "avx2", "avx2-grouped"):
        wide = run([*args, "--packed=timed", f"--packed-kernel={kernel}", source], {10})
        assert wide.stdout == timed.stdout and "words_per_batch=8" in wide.stderr
    net = Aag(20)
    output = 2
    for i in range(2, 21):
        output = net.conjunction(output, 2 * i)
    net.write(source, [output, output ^ 1])
    timed = run([*args, "--packed=timed", source], {10})
    assert "stop=free_inputs support=20 free_inputs=20" in timed.stderr
    adaptive = run([*args, "--frobenius=adaptive", source], {10})
    assert "stop=hit support=20 free_inputs=20" in adaptive.stderr
    assert all(read_model(adaptive.stdout.splitlines(), 20).values())
    view, cnf = tmp / "packed.hc", tmp / "packed.cnf"
    run([*args, "--packed=timed", "--expect", "1=1", "--emit-view", view, "--emit-cnf", cnf, source], {20})
    check_unsat(argparse.Namespace(view=view, cnf=cnf, proof=proof, cadical=CADICAL,
                                   drat=DRAT, cake=CAKE, assume=[]),
                read_aiger(source), None, [(0, True), (1, True)], tmp)


def large_cnf_recovery(exe, tmp):
    circuit = Aag(5)
    root = 2
    for var in range(2, 6):
        root = circuit.conjunction(root, 2 * var)
    source, cnf, proof, model = (tmp / name for name in ("large.aag", "large.cnf", "large.drat", "large.out"))
    circuit.write(source, [root])
    run([exe, "--aiger", "--expect", "0=1", "--emit-cnf", cnf, "--compile-only", source], {0})
    variables, clauses = read_formula(cnf)
    original = [literals for _, literals in clauses]
    command = [exe, "--cnf-circuit=large", "--proof", proof, cnf]
    for rows in (original, original[1:]):
        formula = CNF(variables)
        formula.clauses = rows
        formula.write(cnf)
        answer = run(command, {10})
        model.write_text(answer.stdout)
        verify(cnf, model)
    formula.clauses = [*original, (-1, -2, -3, -4, -5)]
    formula.write(cnf)
    answer = run(command, {20})
    assert "model_rejected=1" in answer.stderr
    check_unsat_proof(cnf, proof, DRAT, CAKE)


def arithmetic_cnf_miter(exe, tmp):
    dimacs = CNF(4)
    def gate(op, a, b):
        return dimacs.gate(op, (a, b))

    words = [[wire for a, b in ((2, 4), (6, 8)) for wire in (gate("xor", a, b), gate("and", a, b))]
             for _ in range(2)]
    differences = [gate("xor", left, right) for left, right in zip(*words, strict=True)]
    root = differences[0]
    for difference in differences[1:]:
        root = gate("and", root ^ 1, difference ^ 1) ^ 1
    for a, b in product((2, 4, 6, 8), repeat=2):
        if a != b:
            gate("and", a, b ^ 1)
    dimacs.clause(root)
    source, proof = tmp / "arithmetic.cnf", tmp / "arithmetic.cnf.proof"
    dimacs.write(source)
    command = [exe, "--cnf-arithmetic=miter", "--proof-format=auto-binary", "--proof", proof, source]
    answer = run(command, {20})
    assert "proved=1" in answer.stderr
    assert proof.read_bytes().startswith(b"hybrid-arith-cnf 1 ")
    check_unsat_proof(source, proof, DRAT, CAKE)
    header, root_line, first_gate, *rest = proof.read_text().splitlines()
    op, out, a, b, c = first_gate.split()
    proof.write_text("\n".join([header, root_line, f"{op} {out} {-int(a)} {b} {c}", *rest]) + "\n")
    try:
        check_unsat_proof(source, proof, DRAT, CAKE)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted CNF arithmetic proof with a modified source gate")


def arithmetic_miters(exe, tmp):
    left, right, proof = (tmp / name for name in ("arith-left.aag", "arith-right.aag", "arithmetic.proof"))
    checker = [sys.executable, Path(__file__).resolve().parents[1] / "tools/validate/circuit.py",
               left, "--miter", right]
    solve = [exe, "--aiger", "--copt=rewrite", "--miter", right, "--arithmetic-proof", proof, left]
    for width, build in ((6, multiplier), (32, adder)):
        for path, other in ((left, False), (right, True)):
            circuit, outputs = build(width, other)
            circuit.write(path, outputs)
        # Preserve the interface while permuting all literal IDs and gate rows.
        header, *rows = right.read_text().splitlines()
        _, last, inputs, _, outputs, _ = header.split()
        last, interface = int(last), int(inputs) + int(outputs)
        renumber = lambda n: 2 * (last + 1 - n // 2) + (n & 1) if n >= 2 else n
        rows = [" ".join(str(renumber(int(lit))) for lit in row.split()) for row in rows]
        right.write_text("\n".join([header, *rows[:interface], *reversed(rows[interface:])]) + "\n")
        run(solve, {20})
        assert "s VERIFIED UNSAT" in run([*checker, "--arithmetic-proof", proof], {0}).stdout
        if build == multiplier:
            header, count, first, *rest = proof.read_text().splitlines()
            a, b, c, low, high = first.split()
            proof.write_text("\n".join([header, count, " ".join((a, b, c, high, low)), *rest]) + "\n")
            run([*checker, "--arithmetic-proof", proof], {1})
    left_net, left_outputs = multiplier(8, False)
    right_net, right_outputs = multiplier(8, True, "one-pair")
    left_net.write(left, left_outputs)
    right_net.write(right, right_outputs)
    result = run(solve, {10})
    assert not proof.read_bytes()
    model = tmp / "arithmetic.model"
    model.write_text(result.stdout)
    assert "s VERIFIED SAT" in run([*checker, "--witness", model], {0}).stdout
    run([*solve[:-3], "--arithmetic-proof", left, left], {2})


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--candidate", type=Path, required=True)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory(prefix="sat-circuit-test-") as directory:
        temp = Path(directory)
        checks = exhaustive(args.candidate, temp)
        proofs(args.candidate, temp)
        packed_cases(args.candidate, temp)
        large_cnf_recovery(args.candidate, temp)
        arithmetic_cnf_miter(args.candidate, temp)
        arithmetic_miters(args.candidate, temp)
        parser(args.candidate, temp)
        print(f"{checks} exhaustive assignment-to-CNF checks, checked miters and parser regressions passed.")
