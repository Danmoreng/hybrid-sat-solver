"""Integration and adversarial checks for the original-input XOR proof route."""
import argparse
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/bench")]
from build_deps import SOURCES
from generate import encode, generate_case
from performance_parity_graph import clausal, data as graph_controls
from process import execute
from validate.model import verify

CAKE = SOURCES / "frat-xor/cake_xlrup/cake_xlrup"
CHECKER = ROOT / "tools/validate/xor_certificate.py"


def run(argv, directory, name, code):
    proc = execute(argv, directory, name, 10, None)
    logs = [(directory / proc[stream]).read_text() for stream in ("stdout", "stderr")]
    assert not proc["timed_out"] and proc["exit_code"] == code, (argv, proc, logs)
    assert "Sanitizer:" not in logs[1] and "runtime error:" not in logs[1], logs[1]
    return logs


def check(directory, formula, proof, code, *flags):
    return run([sys.executable, CHECKER, "--cake", CAKE, *flags, formula, proof],
               directory, "check", code)[0]


def affine_models(exe, directory):
    from itertools import product

    source, proof = directory / "affine.cnf", directory / "affine.proof"
    permutation = [3, 5, 1, 2, 4]
    def parity_rows(rhs):
        result = []
        for support, value in zip(([1, 2, 3], [3, 4, 5], [1, 2, 4, 5]), (0, 1, rhs), strict=True):
            for bits in product((0, 1), repeat=len(support)):
                if sum(bits) % 2 != value:
                    result.append([permutation[var - 1] * (1 - 2 * bit)
                                   for var, bit in zip(support, bits, strict=True)])
        return result

    for kernel in ("sparse", "packed"):
        flags = [exe, f"--affine={kernel}", "--xor=root", "--proof-format=auto-binary", "--proof", proof, source]
        for extra in ([], [[-1, 2, 4]]):
            source.write_text(encode(5, [*parity_rows(1), *extra]))
            _, log = run(flags, directory, "affine", 10)
            assert f"affine_rank={0 if extra else 2}" in log
            assert verify(source, directory / "affine.stdout") == 5
        source.write_text(encode(5, parity_rows(0)))
        run(flags, directory, "affine-unsat", 20)
        assert "s VERIFIED UNSAT" in check(directory, source, proof, 0)


def graph_proofs(exe, directory):
    source, proof = directory / "parity-graph.cnf", directory / "parity-graph.proof"
    for name, family, (variables, rows), _, expected, _ in graph_controls():
        if name not in {"two-components", "third-occurrence", "even-64"}:
            continue
        conflict = expected == "UNSAT"
        for native in (False, True):
            source.write_text(encode(variables, [], rows) if native else encode(variables, clausal(rows)))
            flags = ["--native-xor"] if native else []
            model, log = run([exe, "--xor-graph=degree-two", "--proof-format=xor-binary", *flags,
                              "--proof", proof, source], directory, "graph", 20 if conflict else 10)
            assert "graph_examined=" in log
            if conflict:
                assert "graph_conflict_rows=38" in log
                assert "s VERIFIED UNSAT" in check(directory, source, proof, 0, *flags)
                recorded = proof.read_bytes()
                conflict_step = recorded.rfind(b"xc")
                assert conflict_step > 0
                proof.write_bytes(recorded[:conflict_step])
                assert "s REJECTED" in check(directory, source, proof, 1, *flags)
            else:
                assert "graph_conflict_rows=0" in log
                assert verify(source, directory / "graph.stdout", native=native) == variables


def checks(exe, directory):
    graph_proofs(exe, directory)
    affine_models(exe, directory)
    spec = dict(kind="parity", variables=10, count=7, width=4, seed=814, contradiction=True)
    cnf, native = generate_case(spec)
    formula, xnf = directory / "input.cnf", directory / "input.xnf"
    formula.write_text(cnf)
    xnf.write_text(native)
    proof = directory / "proof.xor"
    for mode in ("off", "extract", "root", "rebuild", "trail", "pivot", "pivot-sparse", "pivot-auto"):
        run([exe, f"--xor={mode}", "--proof-format=xor", "--proof", proof, formula],
            directory, mode, 20)
        assert "s VERIFIED UNSAT" in check(directory, formula, proof, 0)
    original = proof.read_text()
    assert re.search(r"^i x ", original, re.M), original
    assert re.search(r"^i cx \d+ 0 [1-9]", original, re.M), original
    bad_proof = directory / "bad.xor"
    mutations = [
        re.sub(r"^(i x \d+ )(-?)(\d+)", lambda m: m[1] + ("" if m[2] else "-") + m[3],
               original, count=1, flags=re.M),
        re.sub(r"^i cx \d+ 0 .*\n", "", original, count=1, flags=re.M),
        re.sub(r"^(hybrid-xlrup 1 )[0-9a-f]", lambda m: m[1] + ("1" if m[0][-1] == "0" else "0"),
               original, count=1),
    ]
    for mutation in mutations:
        assert mutation != original
        bad_proof.write_text(mutation)
        assert "s REJECTED" in check(directory, formula, bad_proof, 1)
    wrong = directory / "changed.cnf"
    wrong.write_text("c same constraints with different input bytes\n" + cnf)
    assert "mismatch" in check(directory, wrong, proof, 1)

    for mode in ("off", "root", "trail", "pivot", "pivot-sparse", "pivot-auto"):
        run([exe, f"--xor={mode}", "--native-xor", "--proof", proof, xnf], directory, mode, 20)
        assert "s VERIFIED UNSAT" in check(directory, xnf, proof, 0, "--native-xor")

    # These equations imply -5 only under the actual assumptions 1 and 4.
    xnf.write_text("p cnf 5 2\nx 1 2 3 0\nx 2 3 4 5 0\n")
    assumptions = ["--assume", "1", "--assume", "4", "--assume", "5"]
    run([exe, "--xor=trail", "--native-xor", *assumptions, "--proof", proof, xnf], directory, "scoped", 20)
    assert "s VERIFIED UNSAT" in check(directory, xnf, proof, 0, "--native-xor", *assumptions)
    assert "scope mismatch" in check(directory, xnf, proof, 1, "--native-xor", *assumptions[:-2])
    assert "scope mismatch" in check(directory, xnf, proof, 1, "--native-xor", *assumptions[:-1], "-5")
    run([exe, "--xor=trail", "--native-xor", *assumptions[:-1], "-5", xnf], directory, "scoped-sat", 10)
    assert verify(xnf, directory / "scoped-sat.stdout", native=True, assumptions=[1, 4, -5]) == 5

    xnf.write_text("p cnf 4 3\nx 1 -1 0\nx 1 1 2 2 -3 4 0\nx -4 0\n")
    run([exe, "--xor=trail", "--native-xor", xnf], directory, "signed", 10)
    assert verify(xnf, directory / "signed.stdout", native=True) == 4
    xnf.write_text("p cnf 3 1\nx 0\n")
    run([exe, "--xor=root", "--native-xor", "--proof", proof, xnf], directory, "zero", 20)
    assert "s VERIFIED UNSAT" in check(directory, xnf, proof, 0, "--native-xor")

    spec = dict(kind="tseitin", vertices=34, seed=33461, guarded=True, sat=False)
    mixed, _ = generate_case(spec)
    formula.write_text(mixed)
    _, stats = run([exe, "--xor=trail", "--proof", proof, formula], directory, "trail-conflict", 20)
    assert re.search(r" reasons=[1-9]| conflicts=[1-9]", stats), stats
    assert re.search(r"^i cx \d+ -?[1-9]", proof.read_text(), re.M)
    assert "s VERIFIED UNSAT" in check(directory, formula, proof, 0)

    _, stats = run([exe, "--xor=pivot", "--proof", proof, formula], directory, "pivot-conflict", 20)
    assert re.search(r" pivot_assigns=[1-9]", stats), stats
    assert re.search(r" pivot_undos=[1-9]", stats), stats
    assert re.search(r"^i cx \d+ -?[1-9]", proof.read_text(), re.M)
    assert "s VERIFIED UNSAT" in check(directory, formula, proof, 0)

    run([exe, "--xor=pivot", "--proof-format=xor-binary", "--proof", proof, formula],
        directory, "binary-pivot", 20)
    header, scope, body = proof.read_bytes().split(b"\n", 2)
    assert header.startswith(b"hybrid-xlrup 2 ") and scope == b"assumptions 0" and body.startswith(b"xi")
    assert "s VERIFIED UNSAT" in check(directory, formula, proof, 0)
    for mutation in (header + b"\n" + scope + b"\n", proof.read_bytes().replace(b"hybrid-xlrup 2", b"hybrid-xlrup 1", 1)):
        bad_proof.write_bytes(mutation)
        command = [sys.executable, CHECKER, "--cake", CAKE, formula, bad_proof]
        failed = execute(command, directory, "bad-binary", 10, None)
        assert failed["exit_code"] in (1, 2) and "s VERIFIED UNSAT" not in (directory / failed["stdout"]).read_text()

    xnf.write_text("p cnf 5 2\nx 1 2 3 0\nx 2 3 4 5 0\n")
    run([exe, "--xor=pivot", "--proof-format=auto-binary", "--native-xor", *assumptions,
         "--proof", proof, xnf], directory, "scoped-binary", 20)
    assert proof.read_bytes().startswith(b"hybrid-xlrup 2 ")
    assert "s VERIFIED UNSAT" in check(directory, xnf, proof, 0, "--native-xor", *assumptions)
    assert "scope mismatch" in check(directory, xnf, proof, 1, "--native-xor", *assumptions[:-2])

    # A component over the matrix cap remains enforced through the full CNF.
    size = 258
    clauses = [[i, -(i + 1)] for i in range(1, size)] + [[-i, i + 1] for i in range(1, size)]
    formula.write_text(encode(size, clauses))
    _, stats = run([exe, "--xor=trail", formula], directory, "fallback", 10)
    assert "omitted=1" in stats
    assert verify(formula, directory / "fallback.stdout") == size
    formula.write_text(encode(size, [*clauses, [1], [-size]]))
    _, stats = run([exe, "--xor=trail", "--proof", proof, formula], directory, "fallback-unsat", 20)
    assert "omitted=1" in stats
    assert "s VERIFIED UNSAT" in check(directory, formula, proof, 0)

    oversized = dict(kind="oversized-parity", vertices=36, seed=281943, sat=False, attachment=290)
    clausal, native = generate_case(oversized)
    for path, content, args in ((formula, clausal, []), (xnf, native, ["--native-xor"])):
        path.write_text(content)
        _, stats = run([exe, "--xor=root", "--xor-split=root", "--proof", proof, *args, path],
                       directory, "split-root", 20)
        assert "split_groups=1" in stats and re.search(r" split_blocks=[2-9]", stats), stats
        assert re.search(r"^i cx \d+ 0 ", proof.read_text(), re.M)
        assert "s VERIFIED UNSAT" in check(directory, path, proof, 0, *args)

    xnf.write_text("p cnf 257 1\nx " + " ".join(map(str, range(1, 258))) + " 0\n")
    _, stats = run([exe, "--xor=pivot", "--xor-split=root", "--native-xor", xnf],
                   directory, "split-wide", 10)
    assert "split_skipped_rows=1" in stats and verify(xnf, directory / "split-wide.stdout", native=True) == 257
    print("Original-CNF extraction and trail proofs, native XOR, scope and mutation checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="cert-tests-") as temporary:
        checks(args.candidate.resolve(), Path(temporary))
