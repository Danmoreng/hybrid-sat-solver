"""Original ANF oracles, scoped certificates and inference trace rejection."""
import argparse
from itertools import product
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/validate"))
from anf import read_anf, satisfies, scoped, verify_trace
from circuit import evaluate, read_view
from model import read_model

CHECKER = ROOT / "tools/validate/anf.py"
DRAT = ROOT / ".deps/src/drat-trim/drat-trim"
CAKE = ROOT / ".deps/src/frat-xor/cake_xlrup/cake_xlrup"


def run(argv, expected):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=10)
    assert result.returncode in expected, (argv, result.stdout, result.stderr)
    assert "Sanitizer" not in result.stderr and "runtime error:" not in result.stderr
    return result


def regression(exe, folder):
    source = folder / "regression.anf"
    source.write_text("c ElimLin fixture\nx(0) + x1 + x2\nx0*x1 + x1*x2 + 1\n")
    view, trace, cnf, proof = (folder / f"result.{suffix}" for suffix in ("hc", "trace", "cnf", "proof"))
    options = [exe, "--anf-input", "--anf=elimlin", "--xor=root", "--emit-view", view,
               "--emit-anf-trace", trace, "--emit-cnf", cnf, "--proof", proof]
    a = run([*options, source], {10})
    variables, rows = read_anf(source)
    assert read_model(a.stdout.splitlines(), variables)[2]
    assert "substitutions=1" in a.stderr, a.stderr
    assert verify_trace(trace, view, (variables, rows)) >= 1
    run([*options, "--assume", "-2", source], {20})
    certificate = [sys.executable, CHECKER, source, "--view", view, "--trace", trace,
                   "--cnf", cnf, "--proof", proof, "--drat", DRAT, "--cake", CAKE]
    run([*certificate, "--assume", "-2"], {0})
    run(certificate, {1})
    original = trace.read_text().splitlines()
    line = next(index for index, row in enumerate(original[1:], 1) if row.startswith("2 "))
    text = original[line].split()
    text[3] = "2" if text[3] != "2" else "3"
    original[line] = " ".join(text)
    trace.write_text("\n".join(original) + "\n")
    run([*certificate, "--assume", "-2"], {1})

    source.write_text("x0*x1*x2*x3*x4 + 1\n")
    result = run([*options, source], {10})
    assert "exhausted=1" in result.stderr
    assert verify_trace(trace, view, read_anf(source)) == 0
    assert all(read_model(result.stdout.splitlines(), 5).values())


def oracles(exe, folder):
    rng = random.Random(976112)
    source = folder / "generated.anf"
    view, trace = folder / "generated.hc", folder / "generated.trace"
    for index in range(48):
        terms = []
        for row in range(2 + index % 5):
            row_terms = ["*".join(f"x{rng.randrange(4)}" for _ in range(1 + rng.randrange(3)))
                         for _ in range(1 + rng.randrange(4))]
            if rng.randrange(2):
                row_terms.append("1")
            terms.append(" + ".join(row_terms))
        source.write_text("\n".join(terms) + "\n")
        variables, equations = read_anf(source)
        assumptions = [-1] if index % 3 == 0 else []
        rows = scoped(variables, equations, assumptions)
        expected = 20
        for bits in product((False, True), repeat=variables):
            if satisfies(rows, dict(enumerate(bits, 1))):
                expected = 10
                break
        scope = ["--assume", "-1"] if assumptions else []
        for mode in ("off", "elimlin", "xl2", "xl3", "gb-graded", "gb-lex"):
            extra = ["--emit-anf-trace", trace] if mode != "off" else []
            result = run([exe, "--anf-input", f"--anf={mode}", "--emit-view", view,
                          *extra, *scope, source], {expected})
            if expected == 10:
                assert satisfies(rows, read_model(result.stdout.splitlines(), variables))
            if mode == "elimlin":
                verify_trace(trace, view, (variables, rows))


def expansions(exe, folder):
    source = folder / "expansion.anf"
    source.write_text("x0*x1+x2\nx1*x2+x3\nx0*x3+1\nx1\n")
    view, trace, cnf, proof = (folder / f"xl.{suffix}" for suffix in ("hc", "trace", "cnf", "proof"))
    for mode in ("xl2", "xl3", "gb-graded", "gb-lex"):
        result = run([exe, "--anf-input", f"--anf={mode}", "--xor=root", "--emit-view", view,
                      "--emit-anf-trace", trace, "--emit-cnf", cnf, "--proof", proof, source], {20})
        assert "multiplications=0 " not in result.stderr
        rows = trace.read_text().splitlines()
        multiplication = next(i for i, row in enumerate(rows) if row.startswith("4 "))
        verify_trace(trace, view, read_anf(source))
        query = [sys.executable, CHECKER, source, "--view", view, "--cnf", cnf, "--proof", proof,
                 "--trace", trace, "--drat", DRAT, "--cake", CAKE]
        run(query, {0})
        tokens = rows[multiplication].split()
        tokens[3] = "999"
        rows[multiplication] = " ".join(tokens)
        trace.write_text("\n".join(rows) + "\n")
        run(query, {1})


def factorization(exe, folder):
    source = folder / "factor.anf"
    view, trace, cnf, proof = (folder / f"factor.{suffix}" for suffix in ("hc", "trace", "cnf", "proof"))
    argv = [exe, "--anf-input", "--anf=factor", "--emit-view", view, "--emit-anf-trace", trace,
            "--emit-cnf", cnf, "--proof", proof]
    rectangle = "x0*x2+x0*x3+x1*x2+x1*x3"
    for left, right in product((False, True), repeat=2):
        terms = rectangle + ("+x2+x3" if left else "") + ("+x0+x1" if right else "")
        if left and right:
            terms += "+1"
        source.write_text(terms + "\n")
        run([*argv, source], {10})
        original = read_anf(source)
        graph = read_view(view)
        assert verify_trace(trace, view, original) == 1
        for bits in product((False, True), repeat=4):
            assert evaluate(graph, bits) == [satisfies(original[1], dict(enumerate(bits, 1)))]
    source.write_text(rectangle + "+x2+x3+x0+x1+1\n")
    scope = [arg for i in range(1, 5) for arg in ("--assume", f"-{i}")]
    run([*argv, *scope, source], {20})
    check = [sys.executable, CHECKER, source, *scope, "--view", view, "--cnf", cnf, "--proof", proof,
             "--trace", trace, "--drat", DRAT]
    run(check, {0})
    original_trace = trace.read_text()
    trace.write_text(original_trace.replace("3 1 2 0", "3 1 2 3"))
    run(check, {1})
    source.write_text("x0*x2+x1*x2+x1*x3\n")
    run([*argv, source], {10})
    assert verify_trace(trace, view, read_anf(source)) == 0


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--candidate", type=Path, required=True)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory(prefix="sat-anf-test-") as directory:
        folder = Path(directory)
        regression(args.candidate, folder)
        oracles(args.candidate, folder)
        expansions(args.candidate, folder)
        factorization(args.candidate, folder)
        print("48 ANF oracle systems, factor equivalence, ElimLin, scoped certificates, XL and Gröbner trace mutations and limits passed.")
