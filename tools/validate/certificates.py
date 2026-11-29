"""Shared terminal proof dispatch for the independent source checkers."""
import os
import subprocess

from xor_certificate import verify as verify_xor


def check_drat(checker, cnf, proof):
    timeout = float(os.environ.get("SAT_CHECKER_CHILD_SECONDS", "30"))
    result = subprocess.run([str(checker), str(cnf), str(proof)], capture_output=True, text=True, timeout=timeout)
    messages = {line.strip() for line in result.stdout.splitlines()}
    trivial = result.returncode == 1 and "c trivial UNSAT" in messages
    if "s VERIFIED" not in messages or "s NOT VERIFIED" in messages or (result.returncode and not trivial):
        raise ValueError("DRAT checker rejected certificate. " + result.stdout.strip())



def check_unsat_proof(original, proof, drat, cake, native=False, assumptions=(), *, share_checker=None):
    with proof.open("rb") as body:
        prefix = body.read(20)
    if prefix.startswith(b"hybrid-component "):
        from component import verify
        verify(original, proof, drat, cake, native, assumptions)
    elif prefix.startswith(b"hybrid-branches "):
        from branches import verify
        verify(original, proof, drat, cake, native, assumptions)
    elif prefix.startswith(b"hybrid-frontier "):
        from frontier import verify
        verify(original, proof, native, assumptions)
    elif prefix.startswith(b"hybrid-affine "):
        from affine import verify
        verify(original, proof, native, assumptions)
    elif prefix.startswith(b"hybrid-backdoor "):
        from backdoor import verify
        verify(original, proof, native, assumptions)
    elif prefix.startswith(b"hybrid-symmetry "):
        from symmetry import verify
        verify(original, proof, drat, cake, native, assumptions)
    elif prefix.startswith(b"hybrid-share "):
        if share_checker and not native and not assumptions:
            timeout = float(os.environ.get("SAT_CHECKER_CHILD_SECONDS", "30"))
            result = subprocess.run([str(share_checker), str(original), str(proof)], capture_output=True,
                                    text=True, timeout=timeout)
            if result.returncode or result.stdout.splitlines() != ["s VERIFIED UNSAT"]:
                raise ValueError("sharing checker rejected certificate. " + result.stderr.strip())
        else:
            from sharing import verify
            verify(original, proof, native, assumptions)
    elif prefix.startswith(b"hybrid-xlrup "):
        if not cake:
            raise ValueError("hybrid XLRUP certificate requires --cake")
        verify_xor(original, proof, cake, native, list(assumptions))
    elif prefix.startswith(b"hybrid-arith-cnf "):
        if native or assumptions:
            raise ValueError("CNF arithmetic certificates require an unscoped DIMACS formula")
        from arithmetic_cnf import verify
        verify(original, proof)
    else:
        if native or assumptions:
            raise ValueError("standalone DRAT requires unscoped CNF")
        if not drat:
            raise ValueError("DRAT certificate requires --drat")
        check_drat(drat, original, proof)
