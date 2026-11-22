"""Bind a Hybrid XLRUP certificate to a DIMACS query and check it with CakeML."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from model import formula_rows, normalize_xor, read_formula


def parity_clauses(variables, rhs):
    for assignment in range(1 << len(variables)):
        if bool(assignment.bit_count() % 2) != rhs:
            yield [-var if assignment & (1 << bit) else var for bit, var in enumerate(variables)]


def formula_view(formula, native, assumptions, destination):
    if not native:
        with formula.open(encoding="ascii") as source, destination.open("w", encoding="ascii") as out:
            rows = formula_rows(source)
            variables, count = next(rows)
            if any(not lit or abs(lit) > variables for lit in assumptions):
                raise ValueError("assumption outside original variables")
            out.write(f"p cnf {variables} {count + len(assumptions)}\n")
            for _, clause in rows:
                out.write("".join(f"{lit} " for lit in clause) + "0\n")
            for lit in assumptions:
                out.write(f"{lit} 0\n")
        return

    variables, rows = read_formula(formula, native)
    if any(not lit or abs(lit) > variables for lit in assumptions):
        raise ValueError("assumption outside original variables")
    clauses = [literals for xor, literals in rows if not xor]
    equations = [normalize_xor(literals) for xor, literals in rows if xor]
    for support, rhs in equations:
        tail = support
        if len(support) >= 3:
            acc = support[0]
            for var in support[1:-1]:
                if variables >= 2**31 - 2:
                    raise ValueError("XOR encoding exceeds DIMACS variable limit")
                variables += 1
                clauses.extend(parity_clauses([acc, var, variables], False))
                acc = variables
            tail = [acc, support[-1]]
        clauses.extend(parity_clauses(tail, rhs))
    clauses.extend([lit] for lit in assumptions)
    native_rows = [[support[0] if rhs else -support[0], *support[1:]]
                   for support, rhs in equations if support]
    with destination.open("w", encoding="ascii") as out:
        out.write(f"p cnf {variables} {len(clauses) + len(native_rows)}\n")
        for clause in clauses:
            out.write("".join(f"{lit} " for lit in clause) + "0\n")
        for row in native_rows:
            out.write("x " + "".join(f"{lit} " for lit in row) + "0\n")


def verify(original, certificate, cake, native, assumptions):
    with tempfile.TemporaryDirectory(prefix="sat-xlrup-") as tmp, certificate.open("rb") as proof:
        directory = Path(tmp)
        encoded = directory / "query.xnf"
        body = directory / "steps.xlrup"
        # Read a single immutable snapshot for both binding and validation.
        snapshot = directory / "original"
        shutil.copyfile(original, snapshot)
        with snapshot.open("rb") as source:
            digest = sha256()
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
            digest = digest.hexdigest()
        header = proof.readline(256)
        text = f"hybrid-xlrup 1 {digest} {int(native)}\n".encode("ascii")
        binary = f"hybrid-xlrup 2 {digest} {int(native)}\n".encode("ascii")
        if header not in (text, binary):
            raise ValueError("input hash, format, or certificate version mismatch")
        assumption_line = ("assumptions " + "".join(f"{lit} " for lit in assumptions) + "0\n").encode("ascii")
        if proof.readline(len(assumption_line) + 1) != assumption_line:
            raise ValueError("assumption scope mismatch")
        formula_view(snapshot, native, assumptions, encoded)
        with body.open("wb") as out:
            shutil.copyfileobj(proof, out)
        heap = int(os.environ.get("SAT_CAKE_HEAP_MIB", "512"))
        stack = int(os.environ.get("SAT_CAKE_STACK_MIB", "128"))
        codec = "--binary" if header == binary else "--no-binary"
        check = subprocess.run([str(cake), f"--CML_HEAP_SIZE={heap}", f"--CML_STACK_SIZE={stack}",
                                codec, str(encoded), str(body)],
                               text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        output = (check.stdout + check.stderr).strip()
        if check.returncode:
            raise RuntimeError(f"cake_xlrup exited with {check.returncode}. {output}")
        if check.stdout.splitlines().count("s VERIFIED UNSAT") != 1:
            raise ValueError(output or "XLRUP checker rejected certificate")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cake", type=Path, required=True)
    parser.add_argument("--native-xor", action="store_true")
    parser.add_argument("--assume", type=int, action="append", default=[])
    parser.add_argument("formula", type=Path)
    parser.add_argument("certificate", type=Path)
    args = parser.parse_args()
    try:
        verify(args.formula, args.certificate, args.cake, args.native_xor, args.assume)
    except ValueError as error:
        print(f"s REJECTED\nc {error}")
        return 1
    except RuntimeError as error:
        print(f"c {error}")
        return 2
    print("s VERIFIED UNSAT")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
