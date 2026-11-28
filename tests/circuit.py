"""Exhaustive small encodings, parser regressions and independent miter proofs."""
import argparse
from itertools import combinations, product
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


def write_binary(path, net, outputs):
    maximum = net.inputs + len(net.definitions)
    text = f"aig {maximum} {net.inputs} 0 {len(outputs)} {len(net.definitions)}\n"
    data = bytearray((text + "".join(f"{lit}\n" for lit in outputs)).encode("ascii"))
    for index, pair in enumerate(net.definitions, net.inputs + 1):
        a, b = sorted(pair, reverse=True)
        for value in (2 * index - a, a - b):
            while value >= 128:
                data.append(128 | (value & 127))
                value >>= 7
            data.append(value)
    path.write_bytes(data)


def binary_parser(exe, tmp):
    binary, sparse, emitted, view, cnf, proof = (tmp / name for name in (
        "direct.aig", "sparse.aag", "direct-emitted.aig", "direct.hc", "direct.cnf", "direct.proof"))
    prefix = b"aig 5 2 0 4 3\n10\n9\n0\n1\n"
    gates = bytes((1, 3, 2, 0, 1, 5))
    binary.write_bytes(prefix + gates + b"i0 first\no3 constant\nc\ncomment\n")
    sparse.write_text("aag 21 2 0 4 3\n10\n34\n36\n43\n0\n1\n36 43 34\n42 40 40\n40 35 10\n")
    left, original = read_aiger(sparse), read_aiger(binary)
    command = [exe, "--aiger", "--copt=off"]
    for bits in product((False, True), repeat=2):
        values = evaluate(left, bits)
        assert evaluate(original, bits) == values
        expects = [(index, value) for index, value in enumerate(values)]
        flags = [
            token for index, value in expects for token in ("--expect", f"{index}={int(value)}")
        ]
        solved = run([*command, *flags, "--emit-aig", emitted, "--emit-view", view,
                      "--emit-cnf", cnf, binary], {10})
        model = read_model(solved.stdout.splitlines(), 2)
        assert evaluate(original, [model[1], model[2]]) == values
        for assignment in product((False, True), repeat=2):
            value = query_value(left, None, expects, [], assignment)
            assert evaluate(read_aiger(emitted), assignment) == evaluate(read_view(view), assignment) == [value]

    run([*command, "--expect", "2=1", "--emit-view", view, "--emit-cnf", cnf,
         "--proof", proof, binary], {20})
    check_unsat(argparse.Namespace(view=view, cnf=cnf, proof=proof, cadical=CADICAL,
                                   drat=DRAT, cake=CAKE, assume=[]), original, None, [(2, True)], tmp)
    for data in (prefix + gates[:-1], prefix + bytes((0, 0)) + gates[2:],
                 prefix + bytes((1, 6)) + gates[2:], prefix + bytes((255, 255, 255, 255, 16)),
                 prefix + gates + b"o4 invalid\n", prefix.replace(b"10\n", b"12\n", 1) + gates):
        binary.write_bytes(data)
        run([*command, "--expect", "0=1", binary], {2})

    right = tmp / "direct-arithmetic-right.aig"
    for path, other in ((binary, False), (right, True)):
        circuit, outputs = multiplier(6, other)
        write_binary(path, circuit, outputs)
    run([exe, "--aiger", "--copt=rewrite", "--miter", right, "--arithmetic-proof", proof, binary], {20})
    verified = run([sys.executable, ROOT / "tools/validate/circuit.py", binary,
                    "--miter", right, "--arithmetic-proof", proof], {0})
    assert "s VERIFIED UNSAT" in verified.stdout


def automatic_rewrite(exe, tmp):
    src, cnf, proof = (tmp / name for name in ("auto.aag", "auto.cnf", "auto.proof"))
    net = Aag(24)
    root = net.conjunction(2, 4)
    net.write(src, [root])
    command = [exe, "--aiger", "--frobenius=ryzen", "--expect", "0=1", "--assume", "1"]
    chosen = run([*command, "--copt=rewrite", "--copt=auto", "--timing", src], {10})
    assert "mode=off reason=short_search free_inputs=1 live_gates=2" in chosen.stderr
    assert "c circuit_seconds read=" in chosen.stderr
    forced = run([*command, "--copt=auto", "--copt=rewrite", src], {10})
    assert "c copt_decision" not in forced.stderr
    model = read_model(chosen.stdout.splitlines(), 24)
    assert query_value(read_aiger(src), None, [(0, True)], [1], [model[i] for i in range(1, 25)])
    compiled = run([*command, "--copt=auto", "--compile-only", "--emit-cnf", cnf, src], {0})
    assert "mode=rewrite reason=query_contract" in compiled.stderr
    net.write(src, [net.conjunction(root, root ^ 1)])
    proved = run([*command, "--copt=auto", "--proof", proof, "--emit-cnf", cnf, src], {20})
    assert "mode=rewrite reason=query_contract" in proved.stderr
    check_unsat_proof(cnf, proof, DRAT, CAKE)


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

    net = Aag(22)
    output = 2
    for var in range(2, 23):
        output = net.conjunction(output, 2 * var)
    net.write(source, [output ^ 1])
    adaptive_args = [*args, "--frobenius=adaptive"]
    capped = run([*adaptive_args, source], {10})
    assert "stop=free_inputs support=22 free_inputs=22" in capped.stderr
    assert "max_free_inputs=20" in capped.stderr and "c packed_fallback" in capped.stderr
    tuned_args = [*args, "--frobenius=ryzen"]
    tuned_small = run([*tuned_args, source], {10})
    assert "max_free_inputs=20" in tuned_small.stderr and "budget_limit_ms=900" in tuned_small.stderr
    tuned_override = run([*tuned_args, "--packed-max-free=22", source], {10})
    assert "stop=hit support=22 free_inputs=22" in tuned_override.stderr
    extended = run([*adaptive_args, "--packed-max-free=22", source], {10})
    assert "stop=hit support=22 free_inputs=22" in extended.stderr
    assert "assignments=512" in extended.stderr and "c packed_fallback" not in extended.stderr
    assert not any(read_model(extended.stdout.splitlines(), 22).values())
    fixed = [part for var in range(1, 23) for part in ("--assume", str(-var))]
    zero = run([*adaptive_args, *fixed, "--packed-max-free=0", source], {10})
    assert "free_inputs=0" in zero.stderr and "assignments=1" in zero.stderr
    for invalid in ("-1", "33", "184467440737095516160"):
        run([*adaptive_args, f"--packed-max-free={invalid}", source], {2})
    extended_budget = run([*adaptive_args, "--packed-max-free=22", "--packed-budget-ms=2000", source], {10})
    assert extended_budget.stdout == extended.stdout and "budget_limit_ms=2000" in extended_budget.stderr
    for invalid in ("199", "285001", "5s"):
        run([*adaptive_args, f"--packed-budget-ms={invalid}", source], {2})
    fixed = run([*adaptive_args, "--packed-max-free=22", "--packed-budget-ms=60000", "--packed-budget-mode=fixed", source], {10})
    assert "budget_limit_ms=60000" in fixed.stderr
    window = run([*adaptive_args, "--packed-max-free=22", "--packed-budget-ms=60000", "--packed-wall-ms=2000", source], {10})
    budget = next(field for field in window.stderr.split() if field.startswith("budget_limit_ms="))
    assert 200 <= int(budget.split("=")[1]) <= 1000
    run([*adaptive_args, "--packed-budget-mode=fixed", source], {2})
    run([*adaptive_args, "--packed-wall-ms=1999", source], {2})
    run([*adaptive_args, "--packed-wall-ms=600001", source], {2})
    run([*adaptive_args, "--packed-frontier", source], {2})
    run([*adaptive_args, "--packed-frontier", "--packed-wall-ms=300000", "--packed-interval=0:1", source], {2})
    adopted_ceiling = run([*adaptive_args, "--packed-max-free=22", "--packed-budget-ms=285000",
                          "--packed-budget-mode=fixed", source], {10})
    assert adopted_ceiling.stdout == extended.stdout and "budget_limit_ms=285000" in adopted_ceiling.stderr
    narrow = run([*adaptive_args, "--packed-frontier", "--packed-wall-ms=300000", "--packed-max-free=32",
                  "--packed-budget-ms=285000", "--packed-budget-mode=fixed", source], {10})
    assert "budget_limit_ms=900 frontier_budget=0" in narrow.stderr and "c packed_fallback" in narrow.stderr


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
    for rows in (original, original[1:], [*original, *original[:2]], list(reversed(original))):
        formula = CNF(variables)
        formula.clauses = rows
        formula.write(cnf)
        answer = run(command, {10})
        model.write_text(answer.stdout)
        verify(cnf, model)
        shared = run([*command[:-1], "--timing", "--cnf-recovery-index=shared", cnf], {10})
        assert "c recovery_phases" in shared.stderr and "shared_index=1" in shared.stderr
        assert shared.stdout == answer.stdout
        for mode in ("keyed", "keyed-shared", "compact"):
            keyed = run([*command[:-1], "--timing", f"--cnf-recovery-index={mode}", cnf], {10})
            assert "keyed_sort=1" in keyed.stderr and keyed.stdout == answer.stdout
    formula.clauses = original
    formula.write(cnf)
    answer = run([*command[:-1], "--frobenius=adaptive", "--packed-max-free=0", cnf], {10})
    assert "stop=free_inputs" in answer.stderr and "max_free_inputs=0" in answer.stderr
    model.write_text(answer.stdout)
    verify(cnf, model)
    forced = run([*command[:-1], "--packed-kernel=avx512-grouped", "--packed-disable-avx512", cnf], {10})
    assert "requested_kernel=avx512-grouped executed_kernel=wide-grouped isa_fallback=1" in forced.stderr
    model.write_text(forced.stdout)
    verify(cnf, model)
    formula.clauses = [*original, (-1, -2, -3, -4, -5)]
    formula.write(cnf)
    answer = run(command, {20})
    assert "model_rejected=1" in answer.stderr
    check_unsat_proof(cnf, proof, DRAT, CAKE)
    shared = run([*command[:-1], "--cnf-recovery-index=shared", cnf], {20})
    assert "model_rejected=1" in shared.stderr
    check_unsat_proof(cnf, proof, DRAT, CAKE)
    for mode in ("keyed-shared", "compact"):
        combined = run([*command[:-1], f"--cnf-recovery-index={mode}", cnf], {20})
        assert "model_rejected=1" in combined.stderr
        check_unsat_proof(cnf, proof, DRAT, CAKE)

    # The two conjunctions can drive one another. The source CNF still has a model.
    cyclic = CNF(4)
    cyclic.clauses = [(3, -4, -1), (-3, 4), (-3, 1),
                      (4, -3, -2), (-4, 3), (-4, 2), (3,)]
    cyclic.write(cnf)
    for mode in ("separate", "compact"):
        answer = run([*command[:-1], "--timing", f"--cnf-recovery-index={mode}", cnf], {10})
        assert "witness=0" in answer.stderr
        model.write_text(answer.stdout)
        verify(cnf, model)
    # Reversing the asserted value contradicts the original formula. Check the fallback proof.
    cyclic.clauses.append((-3,))
    cyclic.write(cnf)
    for mode in ("separate", "compact"):
        run([*command[:-1], f"--cnf-recovery-index={mode}", cnf], {20})
        check_unsat_proof(cnf, proof, DRAT, CAKE)


    # Shared majority clauses also admit false drivers for the first two inputs.
    ambiguous = CNF(7)
    for out, pins in ((4, (-1, -2, 3)), (5, (1, 2, 4))):
        for a, b in combinations(pins, 2):
            ambiguous.clauses += [(-out, a, b), (out, -a, -b)]
    for out, a, b in ((6, 1, 3), (7, 6, 2)):
        ambiguous.clauses += [(out, -a, -b), (-out, a), (-out, b)]
    ambiguous.clauses += [(5,), (7,)]
    ambiguous.write(cnf)
    answer = run([*command[:-1], "--timing", "--cnf-recovery-index=compact", cnf], {10})
    assert "orientation_resolved=1" in answer.stderr and "witness=1" in answer.stderr
    model.write_text(answer.stdout)
    verify(cnf, model)


def fingerprint(outputs, begin, count):
    checksum = 0xcbf29ce484222325
    for word in range(begin // 64, (begin + count + 63) // 64):
        mask = sum(int(outputs[index]) << (index % 64)
                   for index in range(max(64 * word, begin), min(64 * (word + 1), begin + count)))
        checksum = ((checksum ^ mask) * 0x100000001b3) & ((1 << 64) - 1)
    hits = sum(outputs[begin:begin + count])
    return f"c packed_interval begin={begin} count={count} hits={hits} checksum={checksum}"


def direct_aig_encoding(exe, tmp):
    source = tmp / "direct-encoding.aag"
    net = Aag(5)
    left = net.conjunction(net.xor(2, 4), net.mux(6, 8, 10))
    right = net.conjunction(left, left ^ 1)
    net.write(source, [left, right])
    options = [exe, "--aiger", "--copt=off", "--packed=timed", "--timing"]
    def matched(args, status, materialized):
        eager = run([*options, "--aig-encode=eager", *args, source], {status})
        lazy = run([*options, "--aig-encode=lazy", *args, source], {status})
        assert eager.stdout == lazy.stdout
        assert "cnf_materialized=1" in eager.stderr
        assert f"cnf_materialized={int(materialized)}" in lazy.stderr
        def circuit_stats(result):
            return next(line for line in result.stderr.splitlines() if line.startswith("c circuit_stats "))
        assert circuit_stats(eager) == circuit_stats(lazy)
        return lazy

    matched(["--expect", "0=1", "--assume", "-1"], 10, False)
    matched(["--expect", "1=1"], 20, True)
    matched(["--expect", "0=1", "--packed-interval=3:19"], 0, False)
    eager_cnf, lazy_cnf = (tmp / f"{mode}.cnf" for mode in ("eager", "lazy"))
    for mode, cnf in (("eager", eager_cnf), ("lazy", lazy_cnf)):
        compiled = run([*options, f"--aig-encode={mode}", "--expect", "0=1", "--compile-only",
                        "--emit-cnf", cnf, source], {0})
        assert "cnf_materialized=1" in compiled.stderr
    assert eager_cnf.read_bytes() == lazy_cnf.read_bytes()
    proof = tmp / "direct-encoding.drat"
    matched(["--expect", "1=1", "--emit-cnf", lazy_cnf, "--proof", proof], 20, True)


def packed_intervals(exe, tmp):
    net = Aag(10)
    left = net.conjunction(net.xor(2, 4), net.disjunction(6, 8))
    right = net.disjunction(net.xor(10, 12), net.conjunction(14, 17))
    output = net.xor(net.mux(18, left, right), 20)
    source = tmp / "interval.aag"
    net.write(source, [output ^ 1])
    graph = read_aiger(source)
    outputs = [evaluate(graph, [bool(index & (1 << var)) for var in range(10)])[0]
               for index in range(1024)]
    args = [exe, "--aiger", "--copt=rewrite", "--expect", "0=1", "--packed=timed"]
    kernels = ("graph", "wide", "wide-grouped", "avx2", "avx2-grouped", "avx512", "avx512-grouped",
               "avx512-ternary-grouped", "avx512vl-ternary-grouped")
    for begin, count in ((0, 1024), (67, 733), (513, 3)):
        expected = fingerprint(outputs, begin, count)
        for kernel in kernels:
            command = [*args, f"--packed-kernel={kernel}", f"--packed-interval={begin}:{count}", source]
            assert run(command, {0}).stdout.strip() == expected
            if kernel in ("avx2", "avx2-grouped", "avx512", "avx512-grouped", "avx512-ternary-grouped"):
                assert run([*command[:-1], "--packed-fold-parity", source], {0}).stdout.strip() == expected

    for loop in ("incremental", "batched"):
        for kernel, begin, count in (("graph", 57, 823), ("avx2", 603, 399), ("avx512", 511, 510)):
            result = run([*args, f"--packed-loop={loop}", f"--packed-kernel={kernel}",
                          f"--packed-interval={begin}:{count}", source], {0})
            assert result.stdout.strip() == fingerprint(outputs, begin, count)

    blocked = run([*args, "--packed-kernel=avx512", "--packed-disable-avx512", "--packed-interval=513:3", source], {0})
    assert blocked.stdout.strip() == expected
    assert "requested_kernel=avx512 executed_kernel=wide isa_fallback=1" in blocked.stderr
    run([*args, "--packed-interval=1023:2", source], {2})
    run([*args, "--packed-interval=0:0", source], {2})
    scalar = run([*args, "--packed-kernel=graph", source], {10})
    simd = run([*args, "--packed-kernel=avx512-grouped", source], {10})
    assert scalar.stdout == simd.stdout
    for backend, kernel in (("avx2", "avx2-grouped"), ("avx512", "avx512-ternary-grouped")):
        command = [*args, f"--packed-kernel={kernel}", f"--packed-codegen={backend}"]
        measured = run([*command, "--packed-interval=67:733", source], {0})
        assert measured.stdout.strip() == fingerprint(outputs, 67, 733)

    net.write(source, [1])
    constant = run([*args, "--packed-kernel=avx512", "--packed-interval=0:1", source], {0})
    assert "count=1 hits=1" in constant.stdout
    if sys.maxsize > 2**32:
        large = Aag(32)
        output = 2
        for var in range(2, 33):
            output = large.conjunction(output, 2 * var)
        large.write(source, [output ^ 1])
        last = run([*args[:-1], "--frobenius=adaptive", "--packed-max-free=32",
                    "--packed-kernel=avx2", "--packed-interval=4294967291:5", source], {0})
        assert "begin=4294967291 count=5 hits=4" in last.stdout



def ranked_outputs(outputs, order):
    if order == "ascending" or len(outputs) == 1:
        return outputs
    bits = (len(outputs) - 1).bit_length()
    return [outputs[int(f"{index:0{bits}b}"[::-1], 2)] for index in range(len(outputs))]


def packed_search_orders(exe, tmp):
    source = tmp / "search-order.aag"
    args = [exe, "--aiger", "--copt=off", "--expect", "0=1", "--packed=timed"]

    def circuit(width, accepted):
        net = Aag(width)
        terms = []
        for value in accepted:
            term = 1
            for pin in range(width):
                term = net.conjunction(term, 2 * (pin + 1) + int(not (value >> pin & 1)))
            terms.append(term)
        output = 0
        for term in terms:
            output = net.disjunction(output, term)
        net.write(source, [output])

    counter_sequence = (0, 4, 2, 6, 1, 5, 3, 7)
    for bits in range(8):
        circuit(3, [bits])
        ordered = [value == bits for value in counter_sequence]
        result = run([*args, "--packed-search-order=bit-reversed", "--packed-interval=0:8", source], {0})
        assert result.stdout.strip() == fingerprint(ordered, 0, 8)
        assert "c packed_input_order variables=3,2,1" in result.stderr

    for width, fixed, accepted in ((0, None, [0]), (1, None, [1]), (3, None, [1, 4]),
                                   (7, None, [5, 100]), (9, None, [3, 320]),
                                   (10, 2, [7, 770]), (3, None, [])):
        circuit(width, accepted)
        effective_width = width - int(fixed is not None) if accepted else 0
        free_pins = [pin for pin in range(1, width + 1) if pin != fixed] if accepted else []
        assignments = [sum(((counter >> bit) & 1) << (pin - 1) for bit, pin in enumerate(free_pins))
                       | (1 << (fixed - 1) if fixed else 0) for counter in range(1 << effective_width)]
        flags = ["--assume", str(fixed)] if fixed else []
        for order in ("ascending", "bit-reversed"):
            expected_assignments = ranked_outputs(assignments, order)
            outputs = [value in accepted for value in expected_assignments]
            expected_pins = free_pins if order == "ascending" else free_pins[::-1]
            stop = len(outputs)
            intervals = {(0, stop), (max(0, stop - 3), min(stop, 3))}
            if stop > 64:
                intervals.add((57, min(stop - 57, 21)))
            if stop > 512:
                intervals.add((509, min(stop - 509, 19)))
            for kernel, loop in (("graph", "original"), ("avx2-grouped", "incremental"),
                                 ("avx512-ternary-grouped", "batched")):
                command = [*args, *flags, f"--packed-search-order={order}", f"--packed-kernel={kernel}",
                           f"--packed-loop={loop}"]
                for begin, count in sorted(intervals):
                    result = run([*command, f"--packed-interval={begin}:{count}", source], {0})
                    assert result.stdout.strip() == fingerprint(outputs, begin, count)
                    assert "c packed_input_order variables=" + ",".join(map(str, expected_pins)) + "\n" in result.stderr
                answer = run([*command, source], {10 if accepted else 20})
                if accepted:
                    model = read_model(answer.stdout.splitlines(), width)
                    actual = sum(int(model[var]) << (var - 1) for var in range(1, width + 1))
                    assert actual == expected_assignments[outputs.index(True)]
                    assert f"witness_counter={outputs.index(True)}" in answer.stderr
                else:
                    assert "stop=exhausted" in answer.stderr and "c packed_fallback " in answer.stderr

    circuit(3, [1])
    run([*args, "--packed-search-order=unknown", source], {2})
    run([*args, "--packed-interval-policy=production", source], {2})
    diagnostic = run([exe, "--aiger", "--copt=auto", "--expect", "0=1", "--frobenius=ryzen",
                      "--packed-interval=0:8", source], {0})
    production = run([exe, "--aiger", "--copt=auto", "--expect", "0=1", "--frobenius=ryzen",
                      "--packed-interval=0:8", "--packed-interval-policy=production", source], {0})
    assert diagnostic.stdout == production.stdout
    assert "copt_decision mode=rewrite" in diagnostic.stderr
    assert "copt_decision mode=off" in production.stderr

    circuit(18, [(1 << 18) - 1])
    crossover = [exe, "--aiger", "--copt=auto", "--expect", "0=1", "--frobenius=ryzen",
                 "--packed-aig-fuse=auto", "--packed-codegen=auto", "--packed-interval-policy=production",
                 "--packed-aig-crossover=early-jit", "--packed-interval=262107:37"]
    expected = run([*crossover, source], {0})
    assert "hits=1" in expected.stdout
    assert "copt_decision mode=off" in expected.stderr
    assert ("reason=small_cone" in expected.stderr or "reason=short_search" in expected.stderr)
    forced = run([*crossover, "--packed-disable-avx512", source], {0})
    assert forced.stdout == expected.stdout and "reason=short_search" in forced.stderr
    custom = run([*crossover, "--packed-aig-luts=count", source], {0})
    assert custom.stdout == expected.stdout and "reason=short_search" in custom.stderr

    if sys.maxsize > 2**32:
        net = Aag(32)
        output = 1
        for i in range(512):
            output = net.conjunction(output, 2 * (1 + i % 32))
        net.write(source, [output])
        command = [exe, "--aiger", "--copt=off", "--expect", "0=1", "--frobenius=ryzen",
                   "--packed-max-free=32", "--packed-budget-ms=200", "--packed-budget-mode=fixed"]
        for order in ("ascending", "bit-reversed"):
            answer = run([*command, f"--packed-search-order={order}", source], {10})
            assert "stop=time_budget" in answer.stderr and "c packed_fallback " in answer.stderr
            assert all(read_model(answer.stdout.splitlines(), 32).values())


def generated_schedules(exe, tmp):
    source = tmp / "generated-schedules.aag"
    net = Aag(12)
    wanted = (1097, 2781)
    roots = []
    for target in wanted:
        equality = 1
        for var in range(12):
            equality = net.conjunction(equality, 2 * (var + 1) + int(not (target & (1 << var))))
        roots.append(equality)
    net.write(source, [net.disjunction(*roots)])
    commands = [exe, "--aiger", "--copt=rewrite", "--expect", "0=1", "--packed=timed",
                "--packed-kernel=avx512-ternary-grouped", "--packed-codegen=avx512"]
    expected = [i in wanted for i in range(4096)]
    baseline = run([*commands, source], {10})
    for order in ("source", "locality", "grouped", "reuse"):
        for forwarding in ([], ["--packed-codegen-forward"],
                           ["--packed-codegen-forward", "--packed-codegen-residents=1"],
                           ["--packed-codegen-forward", "--packed-codegen-residents=8", "--packed-slot-reuse=lowest"]):
            args = [*commands, f"--packed-order={order}", *forwarding]
            for begin, count in ((509, 2941), (1537, 2559), (4092, 4)):
                result = run([*args, f"--packed-interval={begin}:{count}", source], {0})
                assert result.stdout.strip() == fingerprint(expected, begin, count)
            assert run([*args, source], {10}).stdout == baseline.stdout
    model = read_model(baseline.stdout.splitlines(), 12)
    assert sum(int(model[var + 1]) << var for var in range(12)) == wanted[0]
    disabled = run([*commands, "--packed-order=locality", "--packed-codegen-forward", "--packed-disable-avx512",
                    "--packed-interval=509:2941", source], {0})
    assert disabled.stdout.strip() == fingerprint(expected, 509, 2941)
    run([*commands, "--packed-order=unknown", source], {2})
    run([*commands, "--packed-codegen-residents=1", source], {2})
    run([*commands, "--packed-codegen=off", "--packed-codegen-forward", source], {2})


def direct_aig_fusion(exe, tmp):
    source = tmp / "direct-ternary.aag"
    args = [exe, "--aiger", "--copt=rewrite", "--packed=timed"]
    for polarity in product((0, 1), repeat=3):
        for shared in (False, True):
            net = Aag(8)
            ports = (3, 1, 2) if shared else (1, 2, 3)
            a, b, c = (2 * port + sign for port, sign in zip(ports, polarity, strict=True))
            carry_prop = net.xor(a, b)
            carry = net.disjunction(net.conjunction(a, b), net.conjunction(c, carry_prop))
            parity = net.xor(net.xor(9, 10), 12)
            degenerate = net.conjunction(14, net.xor(net.xor(14, 14), 16))
            outputs = [carry, parity, degenerate]
            if shared:
                outputs.append(carry_prop)
            net.write(source, outputs)
            graph = read_aiger(source)
            expects = [item for i in range(len(outputs)) for item in ("--expect", f"{i}=1")]
            domain = [all(evaluate(graph, [bool(index & (1 << bit)) for bit in range(8)]))
                      for index in range(256)]
            assert 0 < sum(domain) < len(domain)
            for kernel, codegen in (("wide-grouped", "off"), ("avx2-grouped", "avx2"),
                                    ("avx512-ternary-grouped", "avx512")):
                command = [*args, *expects, f"--packed-kernel={kernel}", f"--packed-codegen={codegen}"]
                for mode in ("off", "maj3", "xor3", "both"):
                    for begin, count in ((0, 256), (61, 137)):
                        actual = run([*command, f"--packed-aig-fuse={mode}",
                                      f"--packed-interval={begin}:{count}", source], {0})
                        assert actual.stdout.strip() == fingerprint(domain, begin, count)
                        if mode == "both":
                            assert "fused_maj3=1 fused_xor3=1" in actual.stderr, actual.stderr
                        if codegen == "avx512" and mode == "both" and begin == 61:
                            fallback = run([*command, "--packed-aig-fuse=both", "--packed-disable-avx512",
                                            "--packed-interval=61:137", source], {0})
                            assert fallback.stdout.strip() == fingerprint(domain, 61, 137)


def additional_aig_cuts(exe, tmp):
    source = tmp / "additional-aig-cuts.aag"
    for shared in (False, True):
        net = Aag(6)
        mux = net.mux(2, 5, 6)
        inner = net.disjunction(8, 11)
        combined = net.conjunction(mux, net.conjunction(inner, 12))
        outputs = [combined, inner ^ 1] if shared else [combined]
        net.write(source, outputs)
        graph = read_aiger(source)
        expects = [item for i in range(len(outputs)) for item in ("--expect", f"{i}={int(i == 0)}")]
        desired = [True, False] if shared else [True]
        domain = [list(evaluate(graph, [bool(index & (1 << bit)) for bit in range(6)])) == desired
                  for index in range(64)]
        command = [exe, "--aiger", "--copt=off", "--packed=timed", "--packed-aig-fuse=both", *expects]
        for mode, planner in product(("off", "count", "select", "ternary"), ("rows", "lookup", "bounded")):
            args = [*command, f"--packed-aig-luts={mode}", f"--packed-cut-planner={planner}"]
            for hardware in (["--packed-kernel=wide-grouped", "--packed-codegen=off"],
                             ["--packed-kernel=avx2-grouped", "--packed-codegen=avx2"],
                             ["--packed-kernel=avx512-ternary-grouped", "--packed-codegen=avx512",
                              "--packed-codegen-forward", "--packed-codegen-residents=4"]):
                actual = run([*args, *hardware, "--packed-interval=3:59", source], {0})
                assert actual.stdout.strip() == fingerprint(domain, 3, 59)
                if not shared and mode == "ternary":
                    assert "aig_luts_applied=0 " not in actual.stderr, actual.stderr


def majority_clauses(out, pins):
    return [clause for a, b in combinations(pins, 2) for clause in ((-out, a, b), (out, -a, -b))]


def parity_clauses(out, pins):
    rows = []
    for values in product((False, True), repeat=len(pins)):
        mismatch = tuple(-lit if value else lit for lit, value in zip(pins, values, strict=True))
        rows.append((*mismatch, out if sum(values) % 2 else -out))
    return rows


def recovered_intervals(exe, tmp):
    source, proof, model = (tmp / f"ternary.{extension}" for extension in ("cnf", "drat", "out"))
    args = [exe, "--cnf-circuit=large", "--cnf-recovery-index=compact", "--frobenius=ryzen"]
    for polarity in product((1, -1), repeat=3):
        for invert_output in (False, True):
            formula = CNF(16)
            pins = tuple(sign * var for var, sign in enumerate(polarity, 1))
            formula.clauses += majority_clauses(8, pins)
            formula.clauses += parity_clauses(9, pins)
            formula.clauses += parity_clauses(16, (15, 9))
            for out, a, b in ((10, 4, -5), (11, 6, 7), (12, 6, 4), (13, 8, 10), (14, 8, 11)):
                formula.clauses += [(out, -a, -b), (-out, a), (-out, b)]
            formula.clauses += [(-3, -13, 15), (-3, 13, -15), (3, -14, 15), (3, 14, -15)]
            # The asserted core output is shared, and 12 has a fixed value in satisfying assignments.
            formula.clauses += [(-16 if invert_output else 16,), (12,)]
            formula.write(source)
            outputs = []
            for index in range(128):
                a, b, c, d, e, f, g = (bool(index & (1 << i)) for i in range(7))
                signed = [bit if sign > 0 else not bit for bit, sign in zip((a, b, c), polarity, strict=True)]
                majority = sum(signed) >= 2
                parity = sum(signed) % 2
                selected = majority and ((d and not e) if c else (f and g))
                outputs.append((bool(selected ^ parity) != invert_output) and f and d)
            assert 0 < sum(outputs) < len(outputs)
            for kernel in ("wide-grouped", "avx2-grouped"):
                command = [*args, f"--packed-kernel={kernel}", "--packed-fuse=both"]
                for begin, count in ((0, 128), (67, 57), (127, 1)):
                    result = run([*command, f"--packed-interval={begin}:{count}", source], {0})
                    assert result.stdout.strip() == fingerprint(outputs, begin, count)
                    assert "fused_maj3=1 fused_xor3=1" in result.stderr
                    assert "variables=1,2,3,4,5,6,7" in result.stderr
            for backend, kernel in (("avx2", "avx2-grouped"), ("avx512", "avx512-ternary-grouped")):
                command = [*args, f"--packed-kernel={kernel}", "--packed-fuse=both", f"--packed-codegen={backend}"]
                for begin, count in ((0, 128), (67, 57)):
                    result = run([*command, f"--packed-interval={begin}:{count}", source], {0})
                    assert result.stdout.strip() == fingerprint(outputs, begin, count)
                if backend == "avx512" and polarity == (1, 1, 1):
                    fallback = run([*command, "--packed-disable-avx512", "--packed-interval=67:57", source], {0})
                    assert fallback.stdout.strip() == fingerprint(outputs, 67, 57)
                    assert "isa_fallback=1" in fallback.stderr and "code_bytes=0" in fallback.stderr
            if polarity == (1, 1, 1):
                automatic = run([*args, "--packed-codegen=auto", "--packed-interval=0:128", source], {0})
                assert automatic.stdout.strip() == fingerprint(outputs, 0, 128) and "code_bytes=0" in automatic.stderr
                for fusion in ("off", "maj3", "xor3", "both"):
                    for kernel in ("avx512-ternary-grouped", "avx512vl-ternary-grouped"):
                        command = [*args, f"--packed-kernel={kernel}", f"--packed-fuse={fusion}"]
                        measured = run([*command, "--packed-interval=0:128", source], {0})
                        assert measured.stdout.strip() == fingerprint(outputs, 0, 128)
                answer = run([*args, "--packed-fuse=both", "--proof", proof, source], {10})
                model.write_text(answer.stdout)
                verify(source, model)
            if polarity == (1, 1, 1) and not invert_output:
                for order, second in product((list(range(1, 8)), [7, 2, 5, 1, 6, 3, 4]), (True, False)):
                    mapping = dict(enumerate(order, 1))
                    renamed = CNF(formula.variables)
                    renamed.clauses = [tuple((1 if lit > 0 else -1) * mapping.get(abs(lit), abs(lit))
                                             for lit in clause) for clause in formula.clauses]
                    pinned = {2: second, 4: True}
                    units = [mapping[var] if value else -mapping[var] for var, value in pinned.items()]
                    renamed.clauses.extend((lit,) for lit in [*units, units[0]])
                    renamed.write(source)
                    free = sorted((var for var in range(1, 8) if var not in pinned), key=mapping.get)
                    free_vars = ",".join(str(mapping[var]) for var in free)
                    reference = []
                    for index in range(1 << len(free)):
                        assignment = sum(int(value) << (var - 1) for var, value in pinned.items())
                        assignment |= sum(((index >> bit) & 1) << (var - 1) for bit, var in enumerate(free))
                        reference.append(outputs[assignment])
                    measured = run([*args, "--cnf-recovery-index=compact-support", "--packed-fuse=both",
                                    "--packed-interval=5:21", source], {0})
                    assert measured.stdout.strip() == fingerprint(reference, 5, 21)
                    assert f"packed_input_order variables={free_vars}" in measured.stderr
                    reversed_reference = ranked_outputs(reference, "bit-reversed")
                    reversed_result = run([*args, "--cnf-recovery-index=compact-support", "--packed-fuse=both",
                                           "--packed-search-order=bit-reversed", "--packed-interval=5:21", source], {0})
                    assert reversed_result.stdout.strip() == fingerprint(reversed_reference, 5, 21)
                    assert "packed_input_order variables=" + ",".join(free_vars.split(",")[::-1]) in reversed_result.stderr
                    if any(reversed_reference):
                        answer = run([*args, "--cnf-recovery-index=compact-support", "--packed-fuse=both",
                                      "--packed-search-order=bit-reversed", source], {10})
                        rank = reversed_reference.index(True)
                        model_values = read_model(answer.stdout.splitlines(), formula.variables)
                        assert f"witness_counter={rank}" in answer.stderr
                        assert all(model_values[mapping[var]] == bool((rank >> bit) & 1)
                                   for bit, var in enumerate(free[::-1]))
                        model.write_text(answer.stdout)
                        verify(source, model)
                    assert "fixed_inputs=2" in measured.stderr
                    assert "packed_fixed_inputs literals=" + ",".join(map(str, sorted(units))) in measured.stderr
                    renamed.clauses.append((-units[0],))
                    renamed.write(source)
                    result = run([*args, "--cnf-recovery-index=compact-support", "--packed-fuse=both",
                                  "--proof", proof, source], {20})
                    assert "stop=conflicting_assumptions" in result.stderr
                    check_unsat_proof(source, proof, DRAT, CAKE)
                formula.write(source)
    # Incomplete coverage and out-of-range intervals cannot produce fingerprints.
    run([*args, "--packed-interval=128:1", source], {2})
    formula.clauses.append((1, 2, 3, 4, 5))
    formula.write(source)
    run([*args, "--packed-interval=0:128", source], {2})
    formula.clauses += [(16,), (-16,)]
    formula.write(source)
    run([*args, "--packed-fuse=both", "--proof", proof, source], {20})
    check_unsat_proof(source, proof, DRAT, CAKE)


    # Gates 4 and 5 agree on every input, and the unit assertion fixes input 3.
    degenerate = CNF(12)
    for out, a, b in ((4, 1, 2), (5, 1, 2), (6, 1, 3), (7, 2, 3),
                      (10, 8, -9), (11, 10, 6), (12, 11, 7)):
        degenerate.clauses += [(out, -a, -b), (-out, a), (-out, b)]
    degenerate.clauses += majority_clauses(8, (4, -5, 3))
    degenerate.clauses += parity_clauses(9, (4, 5, -3))
    degenerate.clauses += [(3,), (12,)]
    degenerate.write(source)
    for kernel in ("wide-grouped", "avx2-grouped"):
        command = [*args, f"--packed-kernel={kernel}", "--packed-fuse=both"]
        result = run([*command, "--packed-interval=0:4", source], {0})
        assert result.stdout.strip() == fingerprint([False] * 3 + [True], 0, 4)
        assert "fused_maj3=1 fused_xor3=1" in result.stderr
        assert "packed_input_order variables=1,2" in result.stderr
        legacy = run([*command, "--cnf-recovery-pins=off", "--packed-interval=0:8", source], {0})
        assert legacy.stdout.strip() == fingerprint([False] * 7 + [True], 0, 8)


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
        direct_aig_encoding(args.candidate, temp)
        packed_intervals(args.candidate, temp)
        packed_search_orders(args.candidate, temp)
        generated_schedules(args.candidate, temp)
        direct_aig_fusion(args.candidate, temp)
        additional_aig_cuts(args.candidate, temp)
        recovered_intervals(args.candidate, temp)
        large_cnf_recovery(args.candidate, temp)
        arithmetic_cnf_miter(args.candidate, temp)
        arithmetic_miters(args.candidate, temp)
        parser(args.candidate, temp)
        binary_parser(args.candidate, temp)
        automatic_rewrite(args.candidate, temp)
        print(f"{checks} exhaustive assignment-to-CNF checks, checked miters and parser regressions passed.")
