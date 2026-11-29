"""Independent models, decomposition certificates and entangled regressions."""
import argparse
from itertools import combinations, product
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/validate"))
sys.path.insert(0, str(ROOT / "tools/bench"))
from model import read_formula, read_model
from frontier import broadcast, contradiction
from backdoor import horn_satisfiable, two_sat_satisfiable, verify_selection
from generate import affine_fixture, deletion_backdoor_fixture, encode, frontier_path, nested_guards

VERIFY = ROOT / "tools/validate/component.py"
DRAT = ROOT / ".deps/src/drat-trim/drat-trim"
CAKE = ROOT / ".deps/src/frat-xor/cake_xlrup/cake_xlrup"


def run(args, codes):
    p = subprocess.run(args, capture_output=True, text=True, timeout=12)
    assert p.returncode in codes and "Sanitizer" not in p.stderr and "runtime error:" not in p.stderr, (
        args, p.returncode, p.stdout, p.stderr)
    return p


def check_backend_totals(outcome, expected_calls):
    def records(label):
        prefix = f"c {label} "
        return [dict((key, int(value)) for key, value in
                     (item.split("=") for item in line[len(prefix):].split()))
                for line in outcome.stderr.splitlines() if line.startswith(prefix)]

    total, = records("cdcl_stats")
    calls = records("cdcl_call")
    assert len(calls) == expected_calls, outcome.stderr
    for key in ("backend_constructions", "backend_queries", "conflicts", "decisions", "propagations", "ticks"):
        assert total[key] == sum(call[key] for call in calls), (key, outcome.stderr)
    return total


def query(path, variables, rows):
    text = [f"p cnf {variables} {len(rows)}"]
    for xor, clause in rows:
        text.append(("x " if xor else "") + "".join(f"{literal} " for literal in clause) + "0")
    path.write_text("\n".join(text) + "\n")


def valid(rows, assumptions, values):
    value = lambda literal: values[abs(literal)] == (literal > 0)
    return all(value(i) for i in assumptions) and all(
        bool(sum(value(i) for i in clause) % 2) if parity else any(value(i) for i in clause)
        for parity, clause in rows)


def random_queries(exe, directory):
    rng = random.Random(774231)
    source = directory / "random.xnf"
    for index in range(64):
        n = 1 + index % 7
        rows = []
        for j in range(1 + index % 11):
            candidates = list(range(1, n + 1))
            if index % 2 == 0 and n > 2:
                candidates = candidates[::2] if j % 2 else candidates[1::2]
            width = rng.randrange(1, min(len(candidates), 4) + 1)
            if index % 4 == 0:
                width = min(width, 2)
            literals = [rng.choice((-1, 1)) * var for var in rng.sample(candidates, width)]
            parity = index % 4 == 1 or (index % 4 == 3 and rng.randrange(3) == 0)
            rows.append((parity, literals))
        scope = [-1] if index % 4 == 0 else []
        query(source, n, rows)
        _, independent = read_formula(source, True)
        assert independent == [(p, tuple(r)) for p, r in rows]
        witnesses = [bits for bits in product((False, True), repeat=n)
                     if valid(independent, scope, dict(enumerate(bits, 1)))]
        assert contradiction(n, independent + [(False, (lit,)) for lit in scope]) == (not witnesses)
        for mode in ("off", "exact", "symbolic", "frontier", "frontier-ordered"):
            result = run([exe, "--native-xor", f"--decompose={mode}",
                          *(["--assume", "-1"] if scope else []), source], {10 if witnesses else 20})
            if witnesses:
                assert valid(independent, scope, read_model(result.stdout.splitlines(), n))


def certificates(exe, directory):
    source, proof, bad = (directory / name for name in ("scoped.xnf", "query.proof", "bad.proof"))
    query(source, 8, [(True, [1, 2]), (False, [3, -3]), (False, [-6, 7, -8])])
    result = run([exe, "--native-xor", "--decompose=symbolic", "--assume", "1", "--assume", "2",
                  "--proof", proof, source], {20})
    assert "parts=3 " in result.stderr and b"hybrid-component " in proof.read_bytes()
    check = [sys.executable, VERIFY, source, "--native-xor", "--drat", DRAT, "--cake", CAKE]
    scope = ["--assume", "1", "--assume", "2"]
    run([*check, *scope, "--proof", proof], {0})
    run([*check, "--assume", "1", "--proof", proof], {1})
    payload = proof.read_bytes().split(b"\n", 4)
    payload[2] = b"rows 1 99"
    bad.write_bytes(b"\n".join(payload))
    run([*check, *scope, "--proof", bad], {1})
    payload = proof.read_bytes().split(b"\n", 4)
    payload[3] = b"variables 2 1 1"
    bad.write_bytes(b"\n".join(payload))
    run([*check, *scope, "--proof", bad], {1})

    # A binary implication cycle needs its RUP unit before the empty clause.
    source = directory / "binary.cnf"
    query(source, 9, [(False, row) for row in ([1, 2], [1, -2], [-1, 2], [-1, -2], [6, -7, 8])])
    run([exe, "--decompose=exact", "--proof", proof, source], {20})
    check = [sys.executable, VERIFY, source, "--drat", DRAT, "--proof"]
    run([*check, proof], {0})
    payload = proof.read_bytes().split(b"\n", 4)
    assert payload[4].count(b"\n") == 2, payload
    payload[4] = b"0\n"
    bad.write_bytes(b"\n".join(payload))
    run([*check, bad], {1})

    query(source, 8, [(False, [1, 2, 3]), (False, [4]), (False, [-4, -5, 6]), (False, [5])])
    result = run([exe, "--decompose=symbolic", source], {10})
    assert "horn=1 " in result.stderr and "bdd=1 " in result.stderr
    assert valid(read_formula(source)[1], [], read_model(result.stdout.splitlines(), 8))

    query(source, 8, [(False, [1]), (False, [2]), (False, [-1, -2, 3]),
                      (False, [-1, -3]), (False, [7, 8])])
    result = run([exe, "--decompose=exact", "--proof", proof, source], {20})
    assert "horn=1 " in result.stderr
    run([*check, proof], {0})


def separator(exe, directory):
    source, proof, bad = (directory / name for name in ("separator.xnf", "branch.proof", "bad-branch.proof"))
    rows = [(False, [1, 2, -3, 3])] * 11 + [(False, [-1, 4, 5, -5])] * 11
    rows.extend([(True, [1, -2, 3]), (True, [2, 3]), (True, [1, 4, 5]), (True, [4, 5])])
    query(source, 5, rows)
    scope = ["--assume", "-2"]
    args = [exe, "--native-xor", "--decompose=separator", "--proof-format=auto-binary",
            *scope, "--proof", proof, source]
    result = run(args, {20})
    assert "separator=1 " in result.stderr and "conditioned_branches=2" in result.stderr
    payload = proof.read_bytes()
    assert payload.startswith(b"hybrid-branches ")
    check = [sys.executable, VERIFY, source, "--native-xor", "--drat", DRAT, "--cake", CAKE]
    run([*check, *scope, "--proof", proof], {0})
    run([*check, "--proof", proof], {1})
    for altered in (payload[:-1], payload.replace(b"split 1\n", b"split 2\n", 1),
                    payload + b"trailing data"):
        bad.write_bytes(altered)
        run([*check, *scope, "--proof", bad], {1})
    rows[-2] = True, [1, -4, 5]
    query(source, 5, rows)
    solve = run(args, {10})
    assert "conditioned_branches=2" in solve.stderr and proof.stat().st_size == 0
    assert valid(rows, [-2], read_model(solve.stdout.splitlines(), 5))


def cached_components(exe, directory):
    source, proof = directory / "cached.xnf", directory / "cached.proof"
    rows = []
    for a, b, c in ((1, 2, 3), (4, 5, 6), (7, 8, 9)):
        rows += [(False, [-a, b, c]), (False, [a, -b, c]), (False, [a]), (True, [-a, b, c])]
    query(source, 9, rows)
    args = [exe, "--native-xor", "--decompose=cached", "--proof-format=auto-binary", "--proof", proof]
    result = run([*args, source], {10})
    assert "cache_hits=2 " in result.stderr and "cache_entries=1" in result.stderr
    assert valid(rows, [], read_model(result.stdout.splitlines(), 9))
    scope = ["--assume", "-7"]
    result = run([*args, *scope, source], {20})
    assert "cache_hits=1 " in result.stderr
    check = [sys.executable, VERIFY, source, "--native-xor", "--drat", DRAT, "--cake", CAKE, "--proof", proof]
    run([*check, *scope], {0})
    run(check, {1})


def normalized_cache(exe, directory):
    source, proof = directory / "normalized-cache.xnf", directory / "normalized-cache.proof"
    rows = [(False, [1]), (False, [2]), (True, [-1, 2, 3]),
            (True, [6, 5, 4, 5, -5]), (False, [4, -4, 6]), (False, [5]), (False, [4, 4]),
            (False, [7]), (False, [8]), (True, [7, 8, 9])]
    query(source, 9, rows)
    args = [exe, "--native-xor", "--decompose=cached-normalized", "--proof-format=auto-binary", "--proof", proof]
    result = run([*args, source], {10})
    assert "cache_hits=1 " in result.stderr and "cache_entries=2 " in result.stderr, result.stderr
    model = read_model(result.stdout.splitlines(), 9)
    assert valid(rows, [], model) and not model[3] and not model[6] and model[9]
    result = run([*args, "--assume", "6", source], {20})
    verify = [sys.executable, VERIFY, source, "--native-xor", "--drat", DRAT, "--cake", CAKE, "--proof", proof]
    run([*verify, "--assume", "6"], {0})
    run(verify, {1})


def conditioned_split(exe, directory):
    source, proof = directory / "root-conditioned.cnf", directory / "root-conditioned.proof"
    groups = 12
    guard = 3 * groups + 1
    clauses = []
    for a in range(1, guard, 3):
        b, c = a + 1, a + 2
        clauses.extend(([a, b, c], [-a, b], [-b, c], [guard, a]))
    base = [(False, clause) for clause in clauses]
    args = [exe, "--decompose=conditioned-components", "--xor=off", "--proof-format=auto-binary", "--proof", proof]
    for unit, scope in (([guard], []), (None, [guard])):
        rows = base + ([(False, unit)] if unit else [])
        query(source, guard, rows)
        options = [item for lit in scope for item in ("--assume", str(lit))]
        result = run([*args, *options, source], {10})
        assert f"conditioned_initial_parts=1 conditioned_residual_parts={groups} " in result.stderr
        assert valid(rows, scope, read_model(result.stdout.splitlines(), guard))
    rows = [*base, (False, [1]), (False, [-1])]
    query(source, guard, rows)
    scope = ["--assume", str(guard)]
    result = run([*args, *scope, source], {20})
    assert "conditioned_fallbacks=1 " in result.stderr
    verify = [sys.executable, VERIFY, source, "--drat", DRAT, "--cake", CAKE, "--proof", proof]
    run([*verify, *scope], {0})
    run(verify, {1})


def frontier_components(exe, directory):
    source, proof, bad = (directory / name for name in ("frontier.xnf", "frontier.proof", "bad-frontier.proof"))
    rows = [(True, [-1, 2, 2]), (True, [-2]), (False, [1, 2, 3])]
    query(source, 3, rows)
    args = [exe, "--native-xor", "--decompose=frontier", "--proof-format=auto-binary", "--proof", proof]
    scope = ["--assume", "-3"]
    result = run([*args, *scope, source], {20})
    assert "frontier=1 " in result.stderr and b"hybrid-frontier " in proof.read_bytes()
    check = [sys.executable, VERIFY, source, "--native-xor", "--drat", DRAT, "--cake", CAKE, "--proof"]
    run([*check, proof, *scope], {0})
    payload = proof.read_bytes()
    bad.write_bytes(payload[:-2] + (b"a" if payload[-2:-1] != b"a" else b"b") + b"\n")
    run([*check, bad, *scope], {1})
    result = run([*args, source], {10})
    assert "frontier=1 " in result.stderr
    assert valid(rows, [], read_model(result.stdout.splitlines(), 3))


def frontier_aligned_factors():
    rng = random.Random(6504)
    for width in range(1, 9):
        for size in range(width + 1):
            for positions in combinations(range(width), size):
                table = rng.getrandbits(1 << size)
                expected = 0
                for assignment in range(1 << width):
                    index = sum(((assignment >> position) & 1) << k for k, position in enumerate(positions))
                    expected |= ((table >> index) & 1) << assignment
                assert broadcast(table, positions, width) == expected


def ordered_frontier(exe, directory):
    source = directory / "ordered.xnf"
    proof, bad = directory / "ordered.proof", directory / "ordered-bad.proof"
    args = [exe, "--native-xor", "--decompose=frontier-ordered", "--proof-format=auto-binary", "--proof", proof]
    check = [sys.executable, VERIFY, source, "--native-xor", "--drat", DRAT, "--cake", CAKE, "--proof"]
    for sat in (False, True):
        variables, clauses, equations = frontier_path({"stages": 48, "grouped": True, "sat": sat})
        rng = random.Random(50201)
        rng.shuffle(clauses)
        rng.shuffle(equations)
        source.write_text(encode(variables, clauses, equations))
        outcome = run([*args, source], {10 if sat else 20})
        assert "frontier_reordered=1 " in outcome.stderr and "frontier=1 " in outcome.stderr, outcome.stderr
        if sat:
            _, source_rows = read_formula(source, True)
            assert valid(source_rows, [], read_model(outcome.stdout.splitlines(), variables))
            continue
        run([*check, proof], {0})
        run([*check, proof, "--assume", "1"], {1})
        payload = proof.read_bytes().splitlines()
        line = next(i for i, row in enumerate(payload) if row.startswith(b"hybrid-frontier 2 "))
        order = payload[line + 1].split()
        for invalid in (order[:-1], [*order[:-1], order[-2]], [*order[:-1], b"0"]):
            altered = payload.copy()
            altered[line + 1] = b" ".join(invalid)
            bad.write_bytes(b"\n".join(altered) + b"\n")
            run([*check, bad], {1})


def symmetry(exe, directory):
    source, proof, bad = (directory / name for name in ("symmetry.cnf", "symmetry.proof", "bad-symmetry.proof"))
    rows = [(False, row) for row in ([2, -3], [-2, 3], [-2, 1], [-2, -1], [3, 1], [3, -1])]
    query(source, 3, rows)
    args = [exe, "--decompose=symmetry", "--proof-format=auto-binary", "--proof", proof]
    outcome = run([*args, source], {20})
    assert "symmetry_pairs=1" in outcome.stderr
    payload = proof.read_bytes().split(b"\n", 4)
    assert payload[0].startswith(b"hybrid-symmetry ") and payload[3] == b"3 -2"
    check = [sys.executable, VERIFY, source, "--drat", DRAT, "--cake", CAKE, "--proof"]
    run([*check, proof], {0})
    payload[3] = b"3 2"
    bad.write_bytes(b"\n".join(payload))
    run([*check, bad], {1})
    scope = ["--assume", "3"]
    outcome = run([*args, *scope, source], {20})
    assert "symmetry_pairs=0" in outcome.stderr
    run([*check, proof, *scope], {0})
    query(source, 3, [row for i, row in enumerate(rows) if i not in (3, 5)])
    outcome = run([*args, source], {10})
    _, surviving = read_formula(source)
    assert valid(surviving, [], read_model(outcome.stdout.splitlines(), 3))


def abstraction(exe, directory):
    source, proof, bad = (directory / name for name in ("abstraction.xnf", "refine.proof", "bad-refine.proof"))
    rows = [(False, [-var]) for var in range(1, 9)]
    rows += [(True, [-1]), (False, list(range(1, 10)))]
    rows += [(False, [1, -1, 5, 6, 7, 8, 9, 10, 11])] * 128
    query(source, 11, rows)
    args = [exe, "--native-xor", "--decompose=abstraction", "--proof-format=auto-binary", "--timing", "--proof", proof]
    scope = ["--assume", "-9"]
    outcome = run([*args, *scope, source], {20})
    assert "abstraction_rounds=2 " in outcome.stderr and "refinement_rows=1 " in outcome.stderr
    check_backend_totals(outcome, 2)
    payload = proof.read_bytes().split(b"\n", 4)
    assert payload[0].startswith(b"hybrid-component ")
    check = [sys.executable, VERIFY, source, "--native-xor", "--drat", DRAT, "--cake", CAKE, "--proof"]
    run([*check, proof, *scope], {0})
    run([*check, proof], {1})
    payload[2] = b"rows 1 999"
    bad.write_bytes(b"\n".join(payload))
    run([*check, bad, *scope], {1})
    outcome = run([*args, source], {10})
    assert "abstraction_rounds=2 " in outcome.stderr and "refinement_rows=1 " in outcome.stderr
    check_backend_totals(outcome, 2)
    assert valid(rows, [], read_model(outcome.stdout.splitlines(), 11))


def abstraction_session(exe, directory):
    source, proof = directory / "session.cnf", directory / "session.proof"
    clauses = [[-var] for var in range(1, 9)] + [list(range(1, 10))]
    clauses += [[1, -1, 5, 6, 7, 8, 9, 10, 11]] * 128
    rows = [(False, clause) for clause in clauses]
    query(source, 11, rows)
    check = [sys.executable, VERIFY, source, "--drat", DRAT, "--cake", CAKE, "--proof", proof]
    for mode, constructions in (("abstraction-incremental", 1), ("abstraction-rebuild", 2)):
        args = [exe, f"--decompose={mode}", "--xor=off", "--proof-format=auto-binary", "--timing", "--proof", proof]
        result = run([*args, "--assume", "-9", source], {20})
        assert "abstraction_rounds=2 " in result.stderr and "abstraction_certificate_replays=1" in result.stderr
        total = check_backend_totals(result, 3)
        assert total["backend_constructions"] == constructions + 1
        assert total["backend_queries"] == 3
        run([*check, "--assume", "-9"], {0})
        run(check, {1})
        run([*check, "--assume", "9"], {1})

        result = run([*args, "--assume", "9", source], {10})
        assert "abstraction_certificate_replays=0" in result.stderr
        assert valid(rows, [9], read_model(result.stdout.splitlines(), 11))


def cubes(exe, directory):
    source, proof, bad = (directory / name for name in ("cubes.xnf", "cubes.proof", "bad-cubes.proof"))
    rows = [(True, [-7])]
    for mask in range(4):
        guards = [-var if mask & (1 << (var - 1)) else var for var in (1, 2)]
        rows.extend([(False, [*guards, 3 + mask]), (False, [*guards, -3 - mask])] * 4)
    query(source, 7, rows)
    scope = ["--assume", "-7"]
    args = [exe, "--native-xor", "--decompose=cubes", "--proof-format=auto-binary", "--timing",
            *scope, "--proof", proof, source]
    outcome = run(args, {20})
    assert "cube_leaves=4 " in outcome.stderr
    check_backend_totals(outcome, 4)
    payload = proof.read_bytes().split(b"\n", 4)
    assert payload[0].startswith(b"hybrid-branches ") and payload[2] != payload[3]
    check = [sys.executable, VERIFY, source, "--native-xor", "--drat", DRAT, "--cake", CAKE, "--proof"]
    run([*check, proof, *scope], {0})
    payload[3] = payload[2]
    bad.write_bytes(b"\n".join(payload))
    run([*check, bad, *scope], {1})
    rows = [row for row in rows if row[1] != [-1, -2, -6]]
    query(source, 7, rows)
    outcome = run(args, {10})
    assert "cube_leaves=4 " in outcome.stderr
    check_backend_totals(outcome, 4)
    assert valid(rows, [-7], read_model(outcome.stdout.splitlines(), 7))


def cube_session(exe, directory):
    source, proof, bad = (directory / name for name in ("cube-session.cnf", "session-branches.proof",
                                                        "session-branches-mutated.proof"))
    rows = [(False, [-7])]
    for mask in range(4):
        guard = [-i if mask & (1 << (i - 1)) else i for i in (1, 2)]
        rows.extend([(False, [*guard, 3 + mask]), (False, [*guard, -3 - mask])] * 4)
    scope = ["--assume", "-7"]
    check = [sys.executable, VERIFY, source, "--drat", DRAT, "--cake", CAKE, "--proof"]
    for mode, retained in (("cubes-incremental", 1), ("cubes-rebuild", 4)):
        query(source, 7, rows)
        args = [exe, f"--decompose={mode}", "--proof-format=auto-binary", "--timing", *scope, "--proof", proof]
        result = run([*args, source], {20})
        assert "cube_leaves=4 " in result.stderr and "cube_replay_leaves=4 " in result.stderr, result.stderr
        total = check_backend_totals(result, 8)
        assert total["backend_constructions"] == retained + 4 and total["backend_queries"] == 8
        run([*check, proof, *scope], {0})
        run([*check, proof, "--assume", "7"], {1})
        payload = proof.read_bytes().split(b"\n", 4)
        payload[3] = payload[2]
        bad.write_bytes(b"\n".join(payload))
        run([*check, bad, *scope], {1})

        satisfiable = [row for row in rows if row[1] != [-1, -2, -6]]
        query(source, 7, satisfiable)
        result = run([*args, source], {10})
        assert "cube_replay_leaves=0 " in result.stderr
        assert valid(satisfiable, [-7], read_model(result.stdout.splitlines(), 7))

        query(source, 7, rows)
        result = run([*args, "--cdcl-conflicts=1", source], {0, 20})
        total = check_backend_totals(result, 1)
        assert total["conflicts"] <= 1
        if result.returncode == 20:
            run([*check, proof, *scope], {0})


def adaptive_cubes(exe, directory):
    source, proof, bad = (directory / name for name in ("adaptive.cnf", "adaptive.proof", "bad-adaptive.proof"))
    args = [exe, "--decompose=adaptive-cubes", "--proof-format=auto-binary", "--timing", "--proof", proof]
    verify = [sys.executable, VERIFY, source, "--drat", DRAT, "--cake", CAKE, "--proof"]
    for sat_leaf in (-1, 0, 3):
        width, clauses = nested_guards({"seed": 91337, "size": 8, "sat_leaf": sat_leaf})
        rows = [(False, clause) for clause in clauses]
        query(source, width, rows)
        result = run([*args, source], {20 if sat_leaf < 0 else 10})
        if sat_leaf < 0:
            payload = proof.read_bytes()
            assert payload.startswith(b"hybrid-branches ") and b"split " in payload
            run([*verify, proof], {0})
            bad.write_bytes(payload[:-1])
            run([*verify, bad], {1})
        else:
            assert valid(rows, [], read_model(result.stdout.splitlines(), width))


def deletion_backdoors(exe, directory):
    rng = random.Random(6905)
    for horn in (False, True):
        for _ in range(100):
            cnf = []
            for _ in range(8):
                ids = rng.sample((1, 2, 3, 4), rng.randint(0, 4 if horn else 2))
                row = [item * rng.choice((-1, 1)) for item in ids]
                if not horn or sum(item > 0 for item in row) <= 1:
                    cnf.append(tuple(row))
            expected = any(valid([(False, row) for row in cnf], [], dict(enumerate(values, 1)))
                           for values in product((False, True), repeat=4))
            solver = horn_satisfiable(4, cnf) if horn else two_sat_satisfiable(cnf)
            assert expected == solver, cnf

    source, proof, bad = (directory / path for path in ("backdoor.cnf", "backdoor.proof", "mutated-backdoor.proof"))
    args = [exe, "--decompose=deletion-backdoor", "--proof-format=auto-binary", "--timing", "--proof", proof]
    verify = [sys.executable, VERIFY, source, "--drat", DRAT, "--cake", CAKE, "--proof"]
    for kind in ("horn", "2sat", "none"):
        width = 2 if kind != "none" else 8
        for open_leaf in ((-1, 0, 3) if kind != "none" else (0,)):
            variables, clauses = deletion_backdoor_fixture(
                {"class": kind, "width": width, "cells": 12, "seed": 3919, "open_leaf": open_leaf})
            rows = [(False, clause) for clause in clauses]
            query(source, variables + 1, rows)
            scope = ["--assume", str(variables + 1)]
            result = run([*args, *scope, source], {20 if open_leaf < 0 else 10})
            if kind == "none":
                assert "backdoor_fallbacks=1" in result.stderr.split()
            else:
                assert f"backdoor_class={1 if kind == 'horn' else 2} backdoor_width=2 " in result.stderr
                line = next(line for line in result.stderr.splitlines() if line.startswith("c backdoor_scope "))
                fields = dict(item.split("=") for item in line.split()[2:])
                verify_selection(source, [variables+1], fields["class"], tuple(map(int, fields["variables"].split(","))))
            if open_leaf >= 0:
                assert valid(rows, [variables+1], read_model(result.stdout.splitlines(), variables+1))
                continue
            run([*verify, proof, *scope], {0})
            run([*verify, proof], {1})
            lines = proof.read_text().splitlines()
            assert lines[0].startswith("hybrid-backdoor 1 ") and len(lines[2].split()) == 4
            for invalid in ("variables 0", "variables 2 1 1", f"variables 1 {variables + 1}"):
                bad.write_text("\n".join([*lines[:2], invalid]) + "\n")
                run([*verify, bad, *scope], {1})


def certified_affine(exe, directory):
    source, proof, bad = (directory / name for name in ("affine-decision.cnf", "affine.proof", "bad-affine.proof"))
    for native in (True, False):
        base = ["--native-xor"] if native else []
        for mode in ("sparse", "packed"):
            args = [exe, f"--affine-decision={mode}", "--proof-format=auto-binary", "--proof", proof, "--timing", *base]
            verify = [sys.executable, VERIFY, source, "--drat", DRAT, "--cake", CAKE, *base, "--proof"]
            for expected in ("SAT", "UNSAT"):
                n, clauses, equations = affine_fixture(
                    {"seed": 43849, "variables": 305, "free": 9, "native": native, "expected": expected})
                source.write_text(encode(n, clauses, equations))
                result = run([*args, source], {10 if expected == "SAT" else 20})
                assert f"affine_status={10 if expected == 'SAT' else 20} " in result.stderr, result.stderr
                assert check_backend_totals(result, 0)["backend_constructions"] == 0
                if expected == "SAT":
                    assert "affine_rank=296 " in result.stderr and "affine_nullity=9 " in result.stderr
                    _, rows = read_formula(source, native)
                    assert valid(rows, [], read_model(result.stdout.splitlines(), n))
                else:
                    run([*verify, proof], {0})
                    if native:
                        data = proof.read_text().splitlines()
                        assert data[0].startswith("hybrid-affine 1 ") and len(data[2].split()) > 3
                        for line in ("origins 1 9000", "origins 2 1 1", "origins 1 1"):
                            bad.write_text("\n".join([*data[:2], line]) + "\n")
                            run([*verify, bad], {1})
        if native:
            # The raw odd zero row keeps its source identity through signed cancellation.
            query(source, 2, [(True, [1, 1]), (True, [2, -2])])
            args = [exe, "--native-xor", "--affine-decision=sparse", "--proof-format=auto-binary", "--proof", proof]
            result = run([*args, "--assume", "1", source], {20})
            assert "affine_status=20 " in result.stderr
            run([*verify, proof, "--assume", "1"], {0})
            run([*verify, proof, "--assume", "-1"], {1})


def affine_reduction(exe, directory):
    source, proof = (directory / name for name in ("mixed-affine.cnf", "mixed-affine.proof"))
    for kernel in ("sparse", "packed"):
        base = [exe, "--native-xor", "--proof-format=auto-binary", "--proof", proof, "--timing"]
        opts = [*base, f"--affine-reduce={kernel}"]
        for expected in ("SAT", "UNSAT"):
            n, clauses, equations = affine_fixture(
                {"seed": 53109, "variables": 43, "free": 5, "native": True, "expected": expected,
                 "mixed_clauses": 48, "block_projection": expected == "UNSAT"})
            source.write_text(encode(n, clauses, equations))
            result = run([*opts, source], {10 if expected == "SAT" else 20})
            assert "rank=38 coordinates=5 domain=32 assignments=32 " in result.stderr, result.stderr
            if expected == "UNSAT":
                assert "c affine_reduction stop=7 " in result.stderr
                assert check_backend_totals(result, 1)["backend_constructions"] == 1
                run([sys.executable, VERIFY, source, "--native-xor", "--cake", CAKE, "--proof", proof], {0})
                continue
            assert "c affine_reduction stop=0 " in result.stderr
            assert check_backend_totals(result, 0)["backend_constructions"] == 0
            _, rows = read_formula(source, True)
            model = read_model(result.stdout.splitlines(), n)
            assert valid(rows, [], model) and not proof.stat().st_size
            scope = 1 if model[1] else -1
            result = run([*opts, "--assume", str(scope), source], {10})
            assert "rank=39 coordinates=4 domain=16 assignments=16 " in result.stderr
            assert valid(rows, [scope], read_model(result.stdout.splitlines(), n))

        query(source, 3, [(True, [1, 2]), (True, [1, -2]), (False, [2, 3])])
        result = run([*opts, source], {20})
        assert "c affine_reduction stop=3 " in result.stderr
        assert check_backend_totals(result, 1)["backend_constructions"] == 1
        run([sys.executable, VERIFY, source, "--native-xor", "--cake", CAKE, "--proof", proof], {0})


def affine_session(exe, directory):
    a, b, reordered = (directory / name for name in ("session-a.cnf", "session-b.cnf", "session-reordered.cnf"))
    rows = [(True, [1, 2, 3]), (True, [4, 5]), (False, [-5])]
    query(a, 5, rows)
    query(b, 5, [(True, [1, 2, -3]), *rows[1:]])
    query(reordered, 5, [rows[1], *rows[::2]])
    jobs = [(a, [1, -2, -3], "SAT", False), (a, [-1, -2, -3], "UNSAT", True),
            (a, [-1, 2, -3], "SAT", True), (b, [-1, -2, -3], "SAT", False),
            (reordered, [-1, -2, -3], "UNSAT", False), (reordered, [], "SAT", True),
            (a, [1, -2, -3], "SAT", False)]
    manifest, output = directory / "affine-batch.tsv", directory / "affine-batch"
    flags = ["--native-xor", "--affine-decision=session", "--proof-format=auto-binary", "--timing"]
    manifest.write_text("".join("\t".join([str(source), *flags, *(flag for lit in scope for flag in ("--assume", str(lit)))]) + "\n"
                                for source, scope, _, _ in jobs))
    run([exe, "--batch", manifest, output], {0})
    for index, (source, scope, expected, reused) in enumerate(jobs, 1):
        item = output / str(index)
        stdout = (item / "solver.stdout").read_text().splitlines()
        stderr = (item / "solver.stderr").read_text()
        assert f"affine_base_rows_loaded={0 if reused else 3} affine_base_rows_reused={3 if reused else 0}" in stderr
        if expected == "SAT":
            _, actual = read_formula(source, True)
            assert valid(actual, scope, read_model(stdout, 5))
        else:
            verify = [sys.executable, VERIFY, source, "--native-xor", "--cake", CAKE, "--proof", item / "proof"]
            run([*verify, *(f"--assume={lit}" for lit in scope)], {0})
            run([*verify], {1})

    for n, pins, selected in ((31, list(range(1, 25)), 2), (1024, [1000, 1010, 1024], 1)):
        query(a, n, [(True, pins)])
        result = run([exe, "--native-xor", "--affine-decision=auto", a], {10})
        assert f"affine_kernel={selected} " in result.stderr
        _, actual = read_formula(a, True)
        assert valid(actual, [], read_model(result.stdout.splitlines(), n))


def xor_observation_gate(exe, directory):
    source, proof = (directory / name for name in ("binary-gate.cnf", "binary-gate.proof"))
    rows = [(True, [1, 2]), (True, [2, -3]), (True, [4, 5, 6])]
    query(source, 6, rows)
    args = [exe, "--native-xor", "--xor=pivot", "--xor-component-stats", "--timing",
            "--proof-format=auto-binary", "--proof", proof]
    for gate in ("all", "gated"):
        opts = [*args, f"--xor-observation={gate}"]
        answer = run([*opts, "--assume", "-1", source], {10})
        assert valid(rows, [-1], read_model(answer.stdout.splitlines(), 6))
        metrics = [dict(item.split("=") for item in line.split()[2:]) for line in answer.stderr.splitlines()
                   if line.startswith("c xor_component ")]
        assert len(metrics) == 2
        binary = next(state for state in metrics if state["input_terms"] == "4")
        high = next(state for state in metrics if state["input_terms"] == "3")
        assert high["enabled"] == "1" and high["observed"] == "3"
        assert binary["gated"] == str(int(gate == "gated"))
        assert binary["observed"] == ("0" if gate == "gated" else "3")
        result = run([*opts, "--assume", "-1", "--assume", "-3", source], {20})
        assert f"gated_initial={int(gate == 'gated')} " in result.stderr
        run([sys.executable, VERIFY, source, "--native-xor", "--cake", CAKE, "--proof", proof,
             "--assume", "-1", "--assume", "-3"], {0})


def backend_work(exe, directory):
    source = directory / "ordinary-work.cnf"
    # Five pigeons in four holes, forced through the ordinary backend.
    pigeons = [list(range(1 + 4 * i, 5 + 4 * i)) for i in range(5)]
    clauses = pigeons + [[-left, -right] for hole in zip(*pigeons) for left, right in combinations(hole, 2)]
    query(source, 20, [(False, clause) for clause in clauses])
    outcome = run([exe, "--counting=off", "--timing", source], {20})
    total = check_backend_totals(outcome, 1)
    assert total["decisions"] > 0, outcome.stderr


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--candidate", type=Path, required=True)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory(prefix="sat-decomp-test-") as tmp:
        directory = Path(tmp)
        backend_work(args.candidate, directory)
        random_queries(args.candidate, directory)
        certificates(args.candidate, directory)
        separator(args.candidate, directory)
        cached_components(args.candidate, directory)
        normalized_cache(args.candidate, directory)
        conditioned_split(args.candidate, directory)
        frontier_components(args.candidate, directory)
        frontier_aligned_factors()
        ordered_frontier(args.candidate, directory)
        symmetry(args.candidate, directory)
        abstraction(args.candidate, directory)
        abstraction_session(args.candidate, directory)
        cubes(args.candidate, directory)
        cube_session(args.candidate, directory)
        adaptive_cubes(args.candidate, directory)
        deletion_backdoors(args.candidate, directory)
        certified_affine(args.candidate, directory)
        affine_reduction(args.candidate, directory)
        xor_observation_gate(args.candidate, directory)
        affine_session(args.candidate, directory)
        print("64 exhaustive systems, width, cache, conditioning, symmetry, refinement, cubes and proof mutations passed.")
