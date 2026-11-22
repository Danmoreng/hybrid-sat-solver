"""Exhaustive weighted source, slack provenance and independent proof tests."""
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


def run(argv, expected=0):
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=20)
    assert proc.returncode == expected and "Sanitizer" not in proc.stderr and "runtime error:" not in proc.stderr, (
        argv, proc.returncode, proc.stdout, proc.stderr)
    return proc


def write(path, variables, rows):
    with path.open("w", encoding="ascii") as out:
        print(f"p pb {variables} {len(rows)}", file=out)
        for relation, bound, terms in rows:
            print(relation, bound, *(f"{weight}:{lit}" for weight, lit in terms), 0, file=out)


def satisfied(rows, bits):
    for relation, bound, terms in rows:
        count = sum(weight for weight, lit in terms if bits[abs(lit) - 1] == (lit > 0))
        if relation == "<=" and count > bound or relation == ">=" and count < bound or relation == "=" and count != bound:
            return False
    return True


def oracles(exe, source, view):
    rng = random.Random(589313)
    count = 0
    for index in range(44):
        variables = 1 + index % 8
        rows = []
        for _ in range(index % 6):
            terms = [(rng.randrange(1, 17), rng.randrange(1, variables + 1) * rng.choice((-1, 1)))
                     for _ in range(rng.randrange(0, 10))]
            rows.append((rng.choice(("=", "<=", ">=")), rng.randrange(-2, sum(w for w, _ in terms) + 3), terms))
        write(source, variables, rows)
        for mode in ("off", "slack"):
            run([exe, "--pb-input", f"--pb={mode}", "--compile-only", "--emit-view", view, source])
            graph = read_view(view)
            for bits in product((False, True), repeat=variables):
                assert evaluate(graph, bits) == [satisfied(rows, bits)], (rows, mode, bits)
                count += 1
    return count


def proofs(exe, directory, source, view):
    check = [sys.executable, ROOT / "tools/validate/pb.py", source]
    trace = directory / "query.trace"
    cnf, certificate = directory / "query.cnf", directory / "query.proof"
    terminal = [*check, "--trace", trace, "--view", view, "--cnf", cnf, "--proof", certificate,
                "--cadical", ROOT / ".deps/src/cadical/build/cadical",
                "--drat", ROOT / ".deps/src/drat-trim/drat-trim"]
    solver = [exe, "--pb-input", "--emit-view", view, "--emit-pb-trace", trace,
              "--emit-cnf", cnf, "--proof", certificate]
    write(source, 2, [(">=", 3, [(3, 1), (2, 2)]), ("<=", 2, [(3, 1)])])
    for mode in ("off", "slack"):
        run([*solver, f"--pb={mode}", source], 20)
        run(terminal)
    rows = trace.read_text().splitlines()
    assert rows[1:] == ["1 1", "2 0"], rows
    trace.write_text("\n".join([rows[0], "1 -1", rows[2]]) + "\n")
    run(terminal, 1)

    write(source, 2, [(">=", 6, [(3, 1), (3, 2)])])
    run([*solver, "--pb=slack", "--assume", "-1", source], 20)
    run([*terminal, "--assume", "-1"])
    run(terminal, 1)

    write(source, 1, [("=", 1, [(2, 1)])])
    run([*solver, "--pb=slack", source], 20)
    assert trace.read_text().splitlines()[1:] == ["1 1", "1 0"]
    run(terminal)

    maximum = 2**63 - 1
    write(source, 3, [(">=", maximum - 1, [(maximum - 2, -1), (1, 2), (1, 2)]),
                      ("<=", maximum, [(maximum, 3)])])
    witness = directory / "model.out"
    for mode in ("off", "slack"):
        answer = run([*solver, f"--pb={mode}", source], 10)
        witness.write_text(answer.stdout)
        run([*check, "--trace", trace, "--witness", witness])

    adder = ("=", 3, [(1, 1), (1, 2), (1, 3), (1, -4), (2, -5)])
    write(source, 5, [adder])
    for mode in ("off", "carry"):
        run([exe, "--pb-input", f"--pb={mode}", "--compile-only", "--emit-view", view, source])
        graph = read_view(view)
        for bits in product((False, True), repeat=5):
            a, b, incoming, total, outgoing = bits
            assert evaluate(graph, bits) == [int(a) + b + incoming == total + 2 * outgoing]
    write(source, 5, [adder, ("=", 1, [(1, 1), (1, 5)])])
    scope = ["--assume", "2", "--assume", "-3"]
    run([*solver, "--pb=carry", *scope, source], 20)
    run([*terminal, *scope])
    original = trace.read_text()
    assert "carry 1 -5 1\n" in original
    trace.write_text(original.replace("carry 1 -5 1\n", "carry 1 -5 -1\n", 1))
    run([*terminal, *scope], 1)

    write(source, 4, [(">=", 8, [(3, -var) for var in range(1, 5)]),
                      ("<=", 2, [(1, -var) for var in range(1, 5)])])
    result = run([*solver, "--pb=cuts", source], 20)
    assert "cut_pairs=1" in result.stderr
    assert trace.read_text().splitlines() == ["p pb-slack 3 1", "cut 1 >= 2 <="]
    run(terminal)
    trace.write_text("p pb-slack 3 1\ncut 1 <= 2 <=\n")
    run(terminal, 1)
    write(source, 2, [(">=", -(2**63), [(1, -1)]), ("<=", 4, [(1, 2)])])
    answer = run([*solver, "--pb=cuts", source], 10)
    assert "overflow_skips=1" in answer.stderr
    witness.write_text(answer.stdout)
    run([*check, "--trace", trace, "--witness", witness])

    write(source, 1, [(">=", 1, [(maximum, 1), (1, -1)])])
    run([exe, "--pb-input", source], 2)
    write(source, 1, [(">=", 1, [(0, 1)])])
    run([exe, "--pb-input", source], 2)
    write(source, 1, [(">=", -(2**63), [(1, 1)])])
    run([exe, "--pb-input", "--emit-pb-trace", source, source], 2)
    run([exe, "--pb-input", "--assume", "2", source], 2)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--candidate", required=True, type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory(prefix="weighted-pb-") as temporary:
        directory = Path(temporary)
        source = directory / "input.pb"
        view = directory / "view.hc"
        count = oracles(args.candidate, source, view)
        proofs(args.candidate, directory, source, view)
    print(f"{count} weighted Boolean assignments, proof mutations and scoped constraints passed.")


if __name__ == "__main__":
    main()
