"""Bounded oracle, differential, certification and runner regression checks."""
import argparse
from itertools import product
import os
from pathlib import Path
import random
import signal
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/bench")]

from build_deps import ARTIFACTS, SOURCES
from generate import encode, generate_case, pigeonhole
from process import execute
from profiles import checker_result, failure_kind, run_case
from performance_four import generated as four_fixture
from performance_mixed import circuit as mixed_fixture, cycle as cyclic_fixture
from performance_gates import CircuitCnf, shuffled as shuffled_gates
from validate.model import read_formula, read_status, verify

LIMITS = {"solver_wall_seconds": 3, "checker_wall_seconds": 5, "memory_bytes": None, "cpu": None}
EDGE = [
    (0, [], "p cnf 0 0\n"),
    (0, [[]], "p cnf 0 1\n0\n"),
    (3, [[3], [-3]], "p cnf 3 2\n3 0\n-3 0\n"),
    (5, [[2, 2, -3], [2, -2], [-5]], "p cnf 5 3\n2 2 -3 0\n2 -2 0\n-5 0\n"),
    (4, [[1, -3], [4]], "c wrapped input\r\np cnf 4 2\r\n1\r\n-3 0 4 0\r\n"),
    (5, [[1, -2], [5]], "\tcomment\n\tp cnf\v5\t2 \r\n1\f-2 0\t5 0"),
    (9, [[9], [-7, 2]], "p cnf 9 2\n9 0\n-7 2 0\n"),
]
MALFORMED = [
    "", "p sat 1 0\n", "p cnf 1 0 extra\n", "p cnf 1 1\n1\n",
    "p cnf 1 0\n0\n", "p cnf 1 1\n2 0\n", "p cnf 1 1\n-2147483648 0\n",
    "p cnf 1 1\n-00\n", "p cnf 1 2\n1 0\n", "p cnf 1 1\n1 0 1\n",
    "p cnf 1 1\np cnf 1 1\n", "p cnf 2147483648 0\n", "1 0\n",
    "p cnf 1 1\n1\x000\n", "p cnf 1 1\n+1 0\n",
]


def brute_force(variables, clauses):
    for assignment in product((False, True), repeat=variables):
        if all(any(assignment[abs(lit) - 1] == (lit > 0) for lit in clause) for clause in clauses):
            return "SAT"
    return "UNSAT"


def oracle_cases():
    yield from EDGE
    rng = random.Random(384401)
    for index in range(100):
        variables = 16 if index >= 96 else rng.randint(1, 8)
        clauses = [[rng.choice((-1, 1)) * rng.randint(1, variables)
                    for _ in range(rng.randint(1, 5))]
                   for _ in range(rng.randint(0, 5 * variables))]
        yield variables, clauses, encode(variables, clauses)
    # The only decision about variables 1 and 2 requires search or a derived clause.
    unsat = [(1, 2), (-1, 2), (1, -2), (-1, -2)]
    yield 16, unsat, encode(16, unsat)


def expect_status(argv, folder, label, expected, formula):
    proc = execute(argv, folder, label, 3, None)
    assert not proc["timed_out"] and not proc["launch_error"], f"{argv}: {proc}"
    stdout = folder / proc["stdout"]
    text = stdout.read_text()
    assert read_status(text.splitlines()) == expected, (label, expected, text)
    assert proc["exit_code"] == (10 if expected == "SAT" else 20), proc
    errors = (folder / proc["stderr"]).read_text()
    assert "runtime error:" not in errors and "Sanitizer:" not in errors, errors
    if expected == "SAT":
        assigned = verify(formula, stdout)
        if label == "candidate":
            assert assigned == read_formula(formula)[0]
    return stdout


def checks(directory, paths):
    for index, (variables, clauses, contents) in enumerate(oracle_cases()):
        formula = directory / f"{index}.cnf"
        formula.write_text(contents, encoding="ascii", newline="")
        expected = brute_force(variables, clauses)
        expect_status([paths["candidate"]["path"], formula], directory, "candidate", expected, formula)
        # Preserve the exact bytes for candidate checking. Upstreams have different whitespace rules.
        canonical = directory / "canonical.cnf"
        canonical.write_text(encode(variables, clauses))
        for solver in ("cadical", "kissat"):
            expect_status([paths[solver]["path"], "-q", canonical], directory, solver, expected, canonical)
    for text in MALFORMED:
        formula = directory / "malformed.cnf"
        formula.write_text(text)
        proc = execute([paths["candidate"]["path"], formula], directory, "invalid", 3, None)
        assert proc["exit_code"] == 2 and not proc["timed_out"], (text, proc)

    # An alias for the original input must never be opened as a writable proof.
    formula = directory / "identity.cnf"
    formula.write_text(encode(1, [[1]]))
    alias = directory / "alias.drat"
    os.link(formula, alias)
    proc = execute([paths["candidate"]["path"], "--proof", alias, formula], directory, "identity", 3, None)
    assert proc["exit_code"] == 2 and formula.read_text() == encode(1, [[1]])

    bad_model = directory / "solver.stdout"
    bad_model.write_text("s SATISFIABLE\nv -1 0\n")
    result = checker_result("SAT", "drat", paths, formula, None, directory, LIMITS, False)
    assert result["status"] == "REJECTED", result
    bad_model.write_text("s SATISFIABLE\nv 1 0\n")
    result = checker_result("SAT", "drat", paths, formula, None, directory, LIMITS, False)
    assert result["status"] == "VERIFIED", result
    formula.write_text("p cnf 3 2\n1 2 0\n3 0\n")
    result = checker_result("SAT", "drat", paths, formula, None, directory, LIMITS, False)
    assert result["detail"] == "INCOMPLETE_MODEL", result
    bad_model.write_text("s SATISFIABLE\nv -3 0\n")
    result = checker_result("SAT", "drat", paths, formula, None, directory, LIMITS, False)
    assert result["detail"] == "INVALID_MODEL", result
    bad_model.write_text("s SATISFIABLE\nv 1 3 0\n")
    result = checker_result("SAT", "drat", paths, formula, None, directory, LIMITS, False)
    assert result["status"] == "VERIFIED", result

    # Corrupt actual emitted proofs for a formula that is UNSAT without an input unit conflict.
    hard = directory / "nontrivial.cnf"
    hard.write_text(encode(2, [[1, 2], [-1, 2], [1, -2], [-1, -2]]))
    for profile in ("candidate", "cadical", "kissat", "cms-default", "cms-parity"):
        folder = directory / profile
        row = run_case(profile, paths, hard, folder, LIMITS, expected="UNSAT")
        assert row["event"] == "SOLVED" and row["proof"]["bytes"] > 0, row
        corrupted = folder / f"truncated.{row['proof']['format']}"
        corrupted.write_bytes(b"")
        result = checker_result("UNSAT", row["proof"]["format"], paths, hard, corrupted, folder, LIMITS, False)
        assert result["status"] == "REJECTED", (profile, result, (folder / "checker.stderr").read_text())

    easy = directory / "walk-sat.cnf"
    easy.write_text(encode(4, [[1, 2], [2, 3], [-3, 4], [-1, -4]]))
    for profile in ("walk-backend", "walk-disabled", "walk-initial-small", "walk-initial-large"):
        for expected, original in (("SAT", easy), ("UNSAT", hard)):
            row = run_case(profile, paths, original, directory / f"{profile}-{expected}", LIMITS, expected=expected)
            assert row["event"] == "SOLVED" and min(row["cdcl_stats"].values()) >= 0, row
    gate = directory / "walk-shape.cnf"
    gate.write_text(encode(128, [[1, 2, -3]] * 500))
    for expected_ticks, formula in ((25000, gate), (0, easy)):
        row = run_case("walk-adaptive", paths, formula, directory / f"adaptive-{expected_ticks}", LIMITS, expected="SAT")
        assert row["event"] == "SOLVED" and row["cdcl_stats"]["initial_walk_ticks"] == expected_ticks, row

    spec = {"kind": "parity", "variables": 10, "count": 5, "width": 3, "seed": 19}
    for contradiction in (False, True):
        _, native = generate_case(dict(spec, contradiction=contradiction))
        formula = directory / "native.xnf"
        formula.write_text(native)
        row = run_case("cms-native", paths, formula, directory / f"native-{contradiction}",
                       LIMITS, native=True, expected="UNSAT" if contradiction else "SAT")
        assert row["event"] == "SOLVED", row


def process_checks(directory):
    script = ("import subprocess, sys, time; "
              "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
              "print(child.pid, flush=True); time.sleep(60)")
    proc = execute([sys.executable, "-c", script], directory, "timeout", 0.35, None)
    assert proc["timed_out"] and proc["exit_code"] == -signal.SIGKILL and proc["wall_seconds"] < 2, proc
    child = int((directory / proc["stdout"]).read_text())
    stat = Path(f"/proc/{child}/stat")
    # The descendant can still be scheduled when wait4 reaps the leader.
    deadline = time.monotonic() + 0.5
    while True:
        try:
            if stat.read_text().rsplit(") ", 1)[1][0] in "ZX":
                break
        except FileNotFoundError:
            break
        assert time.monotonic() < deadline, f"timeout descendant {child} remains live"
        time.sleep(0.01)

    crash = execute([sys.executable, "-c", "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"],
                    directory, "crash", 2, None)
    assert crash["exit_code"] == -signal.SIGKILL and failure_kind(crash, "", "") == "CRASH", crash
    memory = execute([sys.executable, "-c", "bytearray(128 * 1024**2)"],
                     directory, "memory", 2, 64 * 1024**2)
    errors = (directory / memory["stderr"]).read_text()
    assert failure_kind(memory, "", errors) == "MEMORY_FAILURE", (memory, errors)
    missing = execute([directory / "unavailable"], directory, "missing", 2, None)
    assert missing["launch_error"] and missing["exit_code"] is None, missing


def buffered_input(directory, paths):
    formula, proof = directory / "buffered.cnf", directory / "buffered.proof"
    command = [paths["candidate"]["path"], "--cnf-io=buffered", "--proof-format=xor-binary", "--proof", proof]
    for contents in MALFORMED:
        formula.write_bytes(contents.encode("ascii"))
        result = execute([*command, formula], directory, "invalid-buffered", 3, None)
        assert result["exit_code"] == 2 and not result["timed_out"], (contents, result)
    # The first line spans blocks. The final clause is wrapped and has no final newline.
    formula.write_bytes(b"c " + b"x" * (128 * 1024) +
                        b"\r\np cnf 2 4\r\n1 2 0\r\n-1 2 0\r\n1 -2 0\r\n-1\n-2 0")
    result = execute([*command, formula], directory, "buffered", 3, None)
    assert result["exit_code"] == 20, result
    validate = [sys.executable, ROOT / "tools/validate/xor_certificate.py",
                "--cake", paths["cake_xlrup"]["path"], formula, proof]
    assert execute(validate, directory, "buffered-check", 5, None)["exit_code"] == 0
    formula.write_bytes(b"p cnf 3 2\r\nx\r\n1 2 0\r\nx -1 2 0")
    assert execute([*command, "--native-xor", formula], directory, "buffered-native", 3, None)["exit_code"] == 20
    assert execute([*validate, "--native-xor"], directory, "buffered-native-check", 5, None)["exit_code"] == 0


def batch_jobs(directory, paths):
    exe = paths["candidate"]["path"]
    source, contradiction, malformed = (directory / name for name in ("batch formula.cnf", "batch-unsat.cnf",
                                                                       "batch-invalid.cnf"))
    source.write_text(encode(3, [[1, 2], [-1, 3], [-2, 3]]))
    contradiction.write_text(encode(2, [[1, 2], [-1, 2], [1, -2], [-1, -2]]))
    malformed.write_text("p cnf 1 2\n1 0\n")
    items = [(source, [-3], 20), (malformed, [], 2), (source, [1], 10),
             (contradiction, [], 20), (source, [-1], 10)]

    def flags(assumptions):
        return [part for lit in assumptions for part in ("--assume", str(lit))]

    def check(path, assumptions, status, output, witness, proof):
        if status == 10:
            assert verify(path, witness, assumptions=assumptions) == 3
        elif status == 20 and assumptions:
            argv = [sys.executable, ROOT / "tools/validate/xor_certificate.py",
                    "--cake", paths["cake_xlrup"]["path"], *flags(assumptions), path, proof]
            assert execute(argv, output, "scope-check", 5, None)["exit_code"] == 0
        elif status == 20:
            assert checker_result("UNSAT", "drat", paths, path, proof, output, LIMITS, False)["status"] == "VERIFIED"
        else:
            assert not proof.exists()

    for repeat, order in enumerate((items, list(reversed(items)))):
        manifest, output = (directory / f"batch-{repeat}{suffix}" for suffix in (".tsv", "-output"))
        manifest.write_text("".join("\t".join([str(path), *flags(assumptions)]) + "\n"
                                    for path, assumptions, _ in order))
        proc = execute([exe, "--batch", manifest, output], directory, f"batch-{repeat}", 5, None)
        assert proc["exit_code"] == 2 and not proc["timed_out"]
        summaries = (directory / proc["stdout"]).read_text().splitlines()
        assert len(summaries) == len(order)
        for i, (path, assumptions, status) in enumerate(order, 1):
            assert summaries[i - 1].startswith(f"c batch item={i} exit={status} ")
            job = output / str(i)
            single_proof = job / "single.proof"
            single = execute([exe, *flags(assumptions), "--proof", single_proof, path], job, "single", 3, None)
            assert single["exit_code"] == status
            assert (job / single["stdout"]).read_text() == (job / "solver.stdout").read_text()
            check(path, assumptions, status, job, job / "solver.stdout", job / "proof")
            check(path, assumptions, status, job, job / single["stdout"], single_proof)
        reused = execute([exe, "--batch", manifest, output], directory, f"repeat-{repeat}", 3, None)
        assert reused["exit_code"] == 2 and "directory must be new" in (directory / reused["stderr"]).read_text()


def four_search(directory, paths):
    source = directory / "four-width.cnf"
    contradictory = [list(lits) for lits in product(*[(i, -i) for i in range(1, 5)])]
    fixtures = (
        ("seeded-cdcl", four_fixture(78, [4] * 725, 150146), "SAT", True),
        ("contradiction", encode(78, contradictory + [[1, 2, 3, 4]] * 709), "UNSAT", True),
        ("mixed-width", four_fixture(78, [3, 5] * 363, 150379, True), "SAT", False),
    )
    for name, formula, expected, eligible in fixtures:
        source.write_text(formula)
        for mode in ("4cnf-walk", "4cnf-phases", "4cnf-resume"):
            case = directory / f"{name}-{mode}"
            limits = {**LIMITS, "solver_wall_seconds": 10} if name == "seeded-cdcl" else LIMITS
            result = run_case("candidate", paths, source, case, limits, expected=expected,
                              extra_flags=[f"--local-search={mode}", "--cdcl-chrono=backend"])
            assert result["event"] == "SOLVED", result
            counters = result["cdcl_stats"]
            assert (0 < counters["walk_work"] <= 240_000) == eligible, counters
            if name == "seeded-cdcl" and mode in ("4cnf-phases", "4cnf-resume"):
                assert 0 < counters["seed_conflicts"] and counters["walk_best"] < counters["walk_initial"], counters


def gate_sharing(directory, paths):
    exe = paths["candidate"]["path"]
    native_checker = exe.with_name("share-proof-check")
    defs = [[-3, 1], [-3, 2], [3, -1, -2], [-4, 1], [-4, 2], [4, -1, -2]]
    source, proof = directory / "sharing.cnf", directory / "sharing.proof"
    common = [exe, "--cnf-circuit=off", "--counting=off", "--proof", proof]

    source.write_text(encode(4, defs + [[3, 4], [-3, -4]]))
    short = execute([*common, "--cnf-share=short", source], directory, "sharing-short", 3, None)
    assert short["exit_code"] == 20
    assert "merged=1" in (directory / short["stderr"]).read_text()
    python_checker = [sys.executable, ROOT / "tools/validate/component.py", source, "--proof", proof]
    native = [native_checker, source, proof]
    for label, argv in (("sharing-python", python_checker), ("sharing-native", native)):
        assert execute(argv, directory, label, 5, None)["exit_code"] == 0
    stored = proof.read_bytes()
    header, dims, step = stored.decode("ascii").splitlines()
    output, a, b, other, c, d = map(int, step.split())
    proof.write_text(f"{header}\n{dims}\n{output} {a} {b} {other} {c} {-d}\n")
    for label, argv in (("sharing-python-invalid", python_checker), ("sharing-native-invalid", native)):
        assert execute(argv, directory, label, 5, None)["exit_code"] == 1
    proof.write_bytes(stored)

    suffix = [[5, 6], [-5, 6], [5, -6], [-5, -6]]
    source.write_text(encode(6, defs + [[3]] + suffix))
    for mode in ("exact", "short"):
        normal = execute([*common, f"--cnf-share={mode}", source], directory, f"sharing-{mode}-drat", 3, None)
        assert normal["exit_code"] == 20
        assert checker_result("UNSAT", "drat", paths, source, proof, directory, LIMITS, False)["status"] == "VERIFIED"
    source.write_text(encode(4, defs + [[-4]]))
    sat = execute([*common, "--cnf-share=short", source], directory, "sharing-sat", 3, None)
    assert sat["exit_code"] == 10 and verify(source, directory / sat["stdout"]) == 4


def mixed_recovery(directory, paths):
    fixtures = (
        ("xor", mixed_fixture(170019, 15, 252, "xor"), "SAT", "xor"),
        ("mux", mixed_fixture(170029, 14, 224, "mux"), "SAT", "mux"),
        ("missing", mixed_fixture(170057, 14, 212, "mixed", "missing"), "SAT", None),
        ("partial", mixed_fixture(170047, 14, 202, "mixed", "contradiction"), "UNSAT", None),
        ("cycle", cyclic_fixture(), "SAT", None),
    )
    for label, (variables, clauses), expected, cell in fixtures:
        original = directory / f"mixed-{label}.cnf"
        for variant in ("plain", "signed"):
            original.write_text(encode(variables, clauses) if variant == "plain" else
                                shuffled_gates(variables, clauses, 170127))
            mode = cell if cell else "cone"
            job = directory / f"recovery-{label}-{variant}"
            row = run_case(f"cnf-circuit-{mode}", paths, original, job, LIMITS, expected=expected)
            assert row["event"] == "SOLVED", row
            counters = row["recovery_stats"] or {}
            if cell and variant == "plain":
                assert counters[cell] > 0 and counters["witness"] == 1, counters
            elif label == "partial" and variant == "plain":
                assert counters["phases"] > 0 and counters["witness"] == 0, counters
            elif label in {"missing", "cycle"}:
                assert counters.get("witness", 0) == 0, counters


def recovered_cubes(directory, paths):
    circuit = CircuitCnf(8)
    left, right = 1, 8
    for a, b in zip(range(2, 9), range(7, 0, -1), strict=True):
        left, right = circuit.conjunction(left, a), circuit.conjunction(right, b)
    conflict = circuit.disjunction(circuit.conjunction(left, -right), circuit.conjunction(-left, right))
    cnf, proof = directory / "circuit-branches.cnf", directory / "circuit-branches.proof"
    cnf.write_text(encode(circuit.variables, circuit.clauses + [[conflict]]))
    cmd = [paths["candidate"]["path"], "--cnf-cubes=covered", "--proof", proof, cnf]
    refuted = execute(cmd, directory, "circuit-cubes", 3, None)
    assert refuted["exit_code"] == 20
    assert "cube_leaves=4" in (directory / refuted["stderr"]).read_text()
    check = [sys.executable, ROOT / "tools/validate/component.py", cnf, "--proof", proof,
             "--drat", paths["drat-trim"]["path"]]
    assert execute(check, directory, "circuit-cubes-check", 5, None)["exit_code"] == 0
    proof.write_bytes(proof.read_bytes()[:-1])
    assert execute(check, directory, "circuit-cubes-incomplete", 5, None)["exit_code"] == 1
    cnf.write_text(encode(circuit.variables, circuit.clauses + [[left]]))
    satisfied = execute(cmd, directory, "circuit-cubes-sat", 3, None)
    assert satisfied["exit_code"] == 10 and not proof.read_bytes()
    assert verify(cnf, directory / satisfied["stdout"]) == circuit.variables


def counting_cases(directory, paths):
    rng = random.Random(51731)
    for holes in (2, 4, 6):
        n = holes * (holes + 1)
        perm = [0, *rng.sample(range(1, n + 1), n)]
        original = pigeonhole(holes)
        for label, remove in (("full", None), ("edge", -1), ("demand", 0)):
            rows = original.copy()
            if remove is not None:
                del rows[remove]
            rows = [[perm[abs(v)] if v > 0 else -perm[-v] for v in clause] for clause in rows]
            rows.append(rows[-1].copy())  # duplicate conflict edges cannot fill a missing edge
            for row in rows:
                rng.shuffle(row)
            rng.shuffle(rows)
            formula = directory / f"count-{holes}-{label}.cnf"
            formula.write_text(encode(n, rows))
            job = directory / f"count-{holes}-{label}"
            expected = "UNSAT" if remove is None else "SAT"
            result = run_case("candidate", paths, formula, job, LIMITS, expected=expected)
            assert result["event"] == "SOLVED", result
            assert ("counting_stats refuted=1" in (job / "solver.stderr").read_text()) == (remove is None)
            if remove is None:
                disabled = execute([paths["candidate"]["path"], "--counting=off", formula], job, "off", 3, None)
                assert disabled["exit_code"] == 20 and "counting_stats" not in (job / "off.stderr").read_text()


def recovered_circuit_cases(directory, paths):
    # The only satisfying input assignment fixes every primary input, including high bits.
    variables = 11
    previous = 1
    rows = []
    for x in range(2, variables + 1):
        out = x + variables - 1
        rows.extend([[-out, previous], [-out, x], [out, -previous, -x]])
        previous = out
    rows.append([previous])
    n = previous
    rng = random.Random(17251)
    change = [0, *rng.sample(range(1, n + 1), n)]
    for i in range(1, n + 1, 2):
        change[i] = -change[i]

    # A pair of mutually dependent gates plus a free input has no topological order.
    cycle = []
    for x, y in ((1, 2), (2, 1)):
        cycle.extend([[-x, y], [-x, 3], [x, -y, -3]])
    cycle.append([1])
    for name, clauses, count, expected, recovered in (
            ("last", rows, n, "SAT", True),
            ("inconsistent", rows + [[-1]], n, "UNSAT", True),
            ("incomplete", rows[1:], n, "SAT", False),
            ("cycle", cycle, 3, "SAT", False)):
        shuffled = [[change[abs(v)] if v > 0 else -change[-v] for v in clause]
                    for clause in clauses] if count == n else [clause.copy() for clause in clauses]
        for clause in shuffled:
            rng.shuffle(clause)
        rng.shuffle(shuffled)
        formula = directory / f"gates-{name}.cnf"
        formula.write_text(encode(count, shuffled))
        for mode in ("off", "word", "wide"):
            job = directory / f"gates-{name}-{mode}"
            result = run_case(f"cnf-circuit-{mode}", paths, formula, job, LIMITS, expected=expected)
            assert result["event"] == "SOLVED", result
            log = (job / "solver.stderr").read_text()
            assert ("c recovered_circuit " in log) == (recovered and mode != "off"), log


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("run correctness tests without python -O")
    paths = {name: {"path": SOURCES / dep / filename} for name, (dep, filename) in ARTIFACTS.items()}
    paths["candidate"] = {"path": args.candidate.resolve()}
    paths["model_checker"] = {"path": ROOT / "tools/validate/model.py"}
    with tempfile.TemporaryDirectory(prefix="sat-correctness-") as tmp:
        directory = Path(tmp)
        checks(directory, paths)
        counting_cases(directory, paths)
        recovered_circuit_cases(directory, paths)
        buffered_input(directory, paths)
        batch_jobs(directory, paths)
        four_search(directory, paths)
        gate_sharing(directory, paths)
        mixed_recovery(directory, paths)
        recovered_cubes(directory, paths)
        process_checks(directory)
    print("107 exhaustive-oracle cases, 214 differential runs, 13 malformed inputs, "
          "model and proof corruption, native XOR, timeout group, crash, memory limit and missing binary checks passed.")


if __name__ == "__main__":
    main()
