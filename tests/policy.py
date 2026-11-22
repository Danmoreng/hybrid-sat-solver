"""Bounded selection, explicit overrides and both certificate formats."""
import argparse
from itertools import product
from pathlib import Path
import sys
import tempfile

from decomposition import CAKE, DRAT, VERIFY, query, run


def parity(variables, odd):
    return [(False, [var if not bit else -var for var, bit in zip(variables, bits)])
            for bits in product((0, 1), repeat=len(variables)) if sum(bits) % 2 != odd]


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
    print("Policy coverage, native decisions, overrides and independent proofs passed.")


if __name__ == "__main__":
    main()
