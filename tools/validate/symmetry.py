"""Verify CNF symmetry permissions before checking a strengthened query."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import shutil
import tempfile

from certificates import check_drat
from model import read_formula
from xor_certificate import verify as verify_xor


def verify(original, certificate, drat, cake, native, assumptions):
    if native:
        raise ValueError("signed-swap proof requires plain CNF")
    with tempfile.TemporaryDirectory(prefix="sat-symmetry-check-") as tmp, certificate.open("rb") as proof:
        folder = Path(tmp)
        snapshot = folder / "original.cnf"
        shutil.copyfile(original, snapshot)
        digest = sha256(snapshot.read_bytes()).hexdigest()
        if proof.readline(256) != f"hybrid-symmetry 1 {digest}\n".encode("ascii"):
            raise ValueError("symmetry input digest mismatch")
        expected = ["assumptions", str(len(assumptions)), *map(str, assumptions)]
        if proof.readline().decode("ascii").split() != expected:
            raise ValueError("symmetry assumption scope mismatch")
        maximum, source = read_formula(snapshot)
        if maximum > 8192 or len(source) + len(assumptions) > 4000:
            raise ValueError("symmetry source exceeds bounds")
        if any(not 1 <= abs(lit) <= maximum for lit in assumptions):
            raise ValueError("symmetry assumption out of range")
        rows = [literals for _, literals in source] + [(lit,) for lit in assumptions]
        raw = proof.readline(40).split()
        if len(raw) != 2 or raw[0] != b"pairs" or not raw[1].isdigit() or not 1 <= int(raw[1]) <= 8:
            raise ValueError("invalid symmetry pair count")
        reference = Counter(tuple(sorted(row)) for row in rows)
        used = set()
        predicates = []
        for _ in range(int(raw[1])):
            a, b = map(int, proof.readline(64).split())
            if (not 1 <= a <= maximum or not 1 <= abs(b) <= maximum
                    or a == abs(b) or a in used or abs(b) in used):
                raise ValueError("signed exchanges must act on disjoint source pairs")
            permute = {a: b, -a: -b, b: a, -b: -a}
            image = Counter(tuple(sorted(permute.get(lit, lit) for lit in row)) for row in rows)
            if image != reference:
                raise ValueError("signed exchange changes the scoped CNF")
            used.update((a, abs(b)))
            predicates.append((-a, b))
        strengthened = folder / "strengthened.cnf"
        with strengthened.open("w", encoding="ascii") as out:
            out.write(f"p cnf {maximum} {len(rows) + len(predicates)}\n")
            for clause in rows + predicates:
                out.write("".join(f"{lit} " for lit in clause) + "0\n")
        terminal = folder / "terminal.proof"
        with terminal.open("wb") as out:
            shutil.copyfileobj(proof, out)
        with terminal.open("rb") as body:
            prefix = body.read(20)
        if prefix.startswith(b"hybrid-xlrup ") and cake:
            verify_xor(strengthened, terminal, cake, False, [])
        elif not prefix.startswith(b"hybrid-") and drat:
            check_drat(drat, strengthened, terminal)
        else:
            raise ValueError("missing compatible symmetry terminal checker")
