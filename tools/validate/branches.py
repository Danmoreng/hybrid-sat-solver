"""Check that certified conditioned residuals cover the original Boolean query."""
from hashlib import sha256
from pathlib import Path
import tempfile

from certificates import check_unsat_proof
from model import read_formula

MAX_PROOF = 128 * 1024**2
MAX_DEPTH = 6


def residual(path, variables, rows, fixed):
    clauses, equations = [], []
    for is_xor, row in rows:
        unassigned = [lit for lit in row if abs(lit) not in fixed]
        values = [fixed[abs(lit)] == (lit > 0) for lit in row if abs(lit) in fixed]
        if is_xor:
            odd = sum(values) % 2
            if unassigned:
                if odd:
                    unassigned[0] *= -1
                equations.append(unassigned)
            elif not odd:
                clauses.append([])
        elif not any(values):
            clauses.append(unassigned)
    with path.open("w", encoding="ascii") as out:
        out.write(f"p cnf {variables} {len(clauses) + len(equations)}\n")
        for prefix, block in (("", clauses), ("x ", equations)):
            for row in block:
                out.write(prefix + "".join(f"{lit} " for lit in row) + "0\n")


def verify(original, certificate, drat, cake, native, assumptions):
    if certificate.stat().st_size > MAX_PROOF:
        raise ValueError("branch certificate exceeds size limit")
    with tempfile.TemporaryDirectory(prefix="sat-branch-check-") as tmp, certificate.open("rb") as proof:
        directory = Path(tmp)
        snapshot = directory / "original.cnf"
        digest = sha256()
        with original.open("rb") as source, snapshot.open("wb") as saved:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                saved.write(block)
                digest.update(block)
        header = f"hybrid-branches 1 {digest.hexdigest()} {int(native)}\n"
        if proof.readline(256).decode("ascii") != header:
            raise ValueError("branch input hash or format mismatch")
        expected = ["assumptions", str(len(assumptions)), *map(str, assumptions)]
        if proof.readline().decode("ascii").split() != expected:
            raise ValueError("branch assumption scope mismatch")
        variables, source = read_formula(snapshot, native)
        fixed = {}
        for lit in assumptions:
            var, value = abs(lit), lit > 0
            if not 1 <= var <= variables or var in fixed and fixed[var] != value:
                raise ValueError("invalid scoped assumptions in branch proof")
            fixed[var] = value
        rows = [row for row in source if not row[0]] + [row for row in source if row[0]]
        query = directory / "residual.cnf"
        terminal = directory / "residual.proof"

        def visit(depth):
            fields = proof.readline(128).split()
            if len(fields) != 2 or not fields[1].isdigit():
                raise ValueError("invalid branch tree entry")
            tag, value = fields[0], int(fields[1])
            if tag == b"split":
                if depth >= MAX_DEPTH or not 1 <= value <= variables or value in fixed:
                    raise ValueError("invalid branch variable or depth")
                for decision in (False, True):
                    fixed[value] = decision
                    visit(depth + 1)
                del fixed[value]
                return
            if tag != b"leaf" or depth == 0 or value > MAX_PROOF:
                raise ValueError("invalid terminal leaf")
            residual(query, variables, rows, fixed)
            with terminal.open("wb") as body:
                remaining = value
                while remaining:
                    block = proof.read(min(remaining, 1024 * 1024))
                    if not block:
                        raise ValueError("truncated branch leaf")
                    body.write(block)
                    remaining -= len(block)
            with terminal.open("rb") as body:
                if body.read(20).startswith(b"hybrid-branches "):
                    raise ValueError("nested branch bundles are invalid")
            check_unsat_proof(query, terminal, drat, cake, native)

        visit(0)
        if proof.read(1):
            raise ValueError("trailing branch data")
