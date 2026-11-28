"""Bounded selection, explicit overrides and both certificate formats."""
import argparse
from itertools import product
from pathlib import Path
from random import Random
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/bench")]

from decomposition import CAKE, DRAT, VERIFY, query, run
from generate import encode
from performance_gates import duplicate_pair, unique_cones
from performance_mixed import circuit


def parity(variables, odd):
    return [(False, [var if not bit else -var for var, bit in zip(variables, bits)])
            for bits in product((0, 1), repeat=len(variables)) if sum(bits) % 2 != odd]


def progress_profiles(exe, source, proof, check):
    base = [exe, "--policy=adaptive-pivot", "--proof-format=auto-binary",
            "--local-search=adaptive", "--proof", proof]
    bounded = [*base, "--progress=bounded"]
    source.write_text(duplicate_pair(60, 200071))
    result = run([*bounded, source], {20})
    assert "sharing=1" in result.stderr and proof.read_bytes().startswith(b"hybrid-share ")
    run(check, {0})
    result = run([*bounded, "--cnf-share=off", source], {20})
    assert "sharing=0" in result.stderr and not proof.read_bytes().startswith(b"hybrid-share ")
    run(check, {0})

    source.write_text(unique_cones(320, 200087))
    result = run([*bounded, source], {10})
    assert "sharing=0 recovery=0" in result.stderr
    result = run([*base, "--progress=always", source], {10})
    assert "sharing=1 recovery=1" in result.stderr

    source.write_text(encode(*circuit(170019, 15, 252, "xor")))
    result = run([*bounded, source], {10})
    assert "recovery=1" in result.stderr and "witness=1" in result.stderr
    result = run([*bounded, "--cnf-circuit=off", source], {10})
    assert "recovery=0" in result.stderr

    source.write_text(encode(78, [[1, 2, 3, 4]] * 725))
    result = run([*bounded, source], {10})
    assert "walk=1" in result.stderr
    result = run([*bounded, "--local-search=disabled", source], {10})
    assert "walk=0" in result.stderr
    result = run([*base, "--progress=legacy", source], {10})
    assert "progress_stats" not in result.stderr


def recovery_detection(exe, source):
    prefix = [(False, [-1])] + [(False, [-1, -2])] * 1024
    triples = [row for output in range(4, 2800) for row in parity([1, 2, output], False)]
    quads = [row for output in range(2800, 4200) for row in parity([1, 2, 3, output], False)]
    command = [exe, "--frobenius=ryzen", "--cnf-recovery-index=compact"]
    sampled = [*command, "--cnf-recovery-detection=sampled"]
    query(source, 5000, prefix + triples + quads)
    baseline = run([*command, "--cnf-recovery-detection=prefix", source], {10})
    assert "frobenius_stats recover=0" in baseline.stderr and "recovery_detection" not in baseline.stderr

    def signal(result):
        row, = (line for line in result.stderr.splitlines() if line.startswith("c recovery_detection "))
        fields = dict(item.split("=", 1) for item in row.split()[2:])
        fields.pop("seconds")
        return fields

    detected = run([*sampled, source], {10})
    fields = signal(detected)
    assert "frobenius_stats recover=1" in detected.stderr
    assert fields["reason"] == "sampled_parity" and int(fields["parity3"]) > 0 and int(fields["parity4"]) > 0
    reordered = [(native, clause[::-1]) for native, clause in triples + quads]
    Random(221927).shuffle(reordered)
    query(source, 5000, prefix + reordered)
    assert signal(run([*sampled, source], {10})) == fields
    override = run([*sampled, "--cnf-circuit=off", source], {10})
    assert "frobenius_stats recover=0" in override.stderr and "recovery_detection" not in override.stderr

    weak = [(False, clause) for output in range(4, 4200)
            for clause in ((-1, 2, output), (1, -2, -output))] * 2
    query(source, 5000, prefix + weak)
    ordinary = run([*sampled, source], {10})
    weak_fields = signal(ordinary)
    assert "frobenius_stats recover=0" in ordinary.stderr
    assert weak_fields["reason"] == "pattern_miss" and int(weak_fields["complementary"]) > 0
    assert weak_fields["parity3"] == weak_fields["parity4"] == "0"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    exe = parser.parse_args().candidate
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "query"
        proof = Path(temp) / "proof"
        command = [exe, "--policy=adaptive"]
        terms = [row for group in ([1, 2, 3], [1, 2, 4], [1, 3, 4], [2, 3, 4]) for row in parity(group, True)]
        query(source, 6, terms)
        result = run([*command, source], {10})
        assert "reason=clausal_affine xor=root decompose=off" in result.stderr
        query(source, 6, terms + [(False, [5, 6])])
        result = run([*command, source], {10})
        assert "reason=clausal_mixed xor=trail decompose=off" in result.stderr
        query(source, 6, [(False, [5, 6])] * 1024 + terms)
        result = run([*command, source], {10})
        assert "reason=no_substantial_parity xor=off decompose=off sampled_clauses=1024" in result.stderr

        query(source, 6, terms + parity([1, 2, 3], False))
        run([*command, "--proof", proof, source], {20})
        check = [sys.executable, VERIFY, source, "--drat", DRAT, "--cake", CAKE, "--proof", proof]
        run(check, {0})

        query(source, 6, [(True, [1, 2]), (False, [3]), (False, [-3]), (False, [5])])
        result = run([*command, "--native-xor", "--proof", proof, source], {20})
        assert "reason=native_affine xor=root decompose=exact" in result.stderr
        assert proof.read_bytes().startswith(b"hybrid-component ")
        run([*check, "--native-xor"], {0})
        query(source, 6, [(True, [1, 2]), (False, [1, 3])])
        result = run([*command, "--native-xor", source], {10})
        assert "reason=native_mixed xor=trail decompose=off" in result.stderr
        result = run([*command, "--native-xor", "--xor=off", "--decompose=exact", source], {10})
        assert "reason=native_mixed xor=off decompose=exact" in result.stderr

        auto = [*command, "--proof-format=auto", "--proof", proof]
        query(source, 2, [(False, clause) for clause in ([1, 2], [1, -2], [-1, 2], [-1, -2])])
        result = run([*auto, source], {20})
        assert "format=drat requested=1 chrono_disabled=0" in result.stderr
        assert proof.read_bytes() and not proof.read_bytes().startswith(b"hybrid-")
        run(check, {0})
        auto_binary = [*command, "--proof-format=auto-binary", "--proof", proof]
        result = run([*auto_binary, source], {20})
        assert "format=drat requested=1 chrono_disabled=0" in result.stderr
        run(check, {0})
        result = run([*auto, "--cdcl-chrono=off", source], {20})
        assert "format=drat requested=1 chrono_disabled=1" in result.stderr
        run(check, {0})
        scope = ["--assume", "1"]
        run([*auto, *scope, source], {20})
        assert proof.read_bytes().startswith(b"hybrid-xlrup ")
        run([*check, *scope], {0})
        query(source, 6, terms + parity([1, 2, 3], False) + [(False, [5, 6])])
        result = run([*auto, "--cdcl-chrono=backend", source], {20})
        assert "reason=clausal_mixed xor=trail" in result.stderr
        assert "format=hybrid requested=1 chrono_disabled=1" in result.stderr
        run(check, {0})
        combined = [exe, "--policy=adaptive-pivot", "--proof-format=auto-binary", "--xor-split=root",
                    "--proof", proof, source]
        result = run(combined, {20})
        assert "reason=clausal_mixed xor=pivot" in result.stderr
        assert "format=hybrid-binary requested=1 chrono_disabled=1" in result.stderr
        run(check, {0})

        query(source, 6, [(True, [1, 2, 3]), (True, [-1, 2, 3]), (False, [4])])
        result = run([*auto_binary, "--native-xor", source], {20})
        assert "decompose=exact" in result.stderr
        assert proof.read_bytes().startswith(b"hybrid-component ")
        assert b"hybrid-xlrup 2 " in proof.read_bytes()
        run([*check, "--native-xor"], {0})
        progress_profiles(exe, source, proof, check)
        recovery_detection(exe, source)
    print("Policy coverage, native decisions, overrides and independent proofs passed.")


if __name__ == "__main__":
    main()
