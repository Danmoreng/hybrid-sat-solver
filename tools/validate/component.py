"""Verify a selected subset certificate against the original scoped problem."""
import argparse
from hashlib import sha256
from pathlib import Path
import shutil
from subprocess import TimeoutExpired
import tempfile

from certificates import check_unsat_proof
from model import read_formula, verify as verify_model


def counted(line, name):
    fields = line.split()
    if len(fields) < 2 or fields[0] != name:
        raise ValueError("invalid component certificate field")
    count, *data = list(map(int, fields[1:]))
    if count != len(data):
        raise ValueError("component certificate field size mismatch")
    return data


def verify(original, certificate, drat, cake, native, assumptions):
    with tempfile.TemporaryDirectory(prefix="sat-component-check-") as tmp, certificate.open("rb") as proof:
        directory = Path(tmp)
        snapshot = directory / "original"
        shutil.copyfile(original, snapshot)
        digest = sha256()
        with snapshot.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        header = f"hybrid-component 1 {digest.hexdigest()} {int(native)}\n"
        if proof.readline(256).decode("ascii") != header:
            raise ValueError("component input hash or format mismatch")
        if counted(proof.readline().decode("ascii"), "assumptions") != list(assumptions):
            raise ValueError("component proof assumption scope mismatch")
        selected = counted(proof.readline().decode("ascii"), "rows")
        variables = counted(proof.readline().decode("ascii"), "variables")

        maximum, read = read_formula(snapshot, native)
        if any(not 0 < abs(lit) <= maximum for lit in assumptions):
            raise ValueError("component assumption out of range")
        original_rows = [row for row in read if not row[0]] + [row for row in read if row[0]]
        original_rows.extend((False, (lit,)) for lit in assumptions)
        if not selected or selected != sorted(set(selected)) or not 0 <= selected[0] <= selected[-1] < len(original_rows):
            raise ValueError("invalid component source row IDs")
        chosen = [original_rows[index] for index in selected]
        if variables != sorted({abs(lit) for _, clause in chosen for lit in clause}):
            raise ValueError("component proof variable map does not match source rows")
        mapped = {var: idx + 1 for idx, var in enumerate(variables)}
        sub = directory / "component.cnf"
        with sub.open("w", encoding="ascii") as out:
            out.write(f"p cnf {len(variables)} {len(chosen)}\n")
            for is_xor, literals in sorted(chosen, key=lambda row: row[0]):
                if is_xor:
                    out.write("x ")
                for lit in literals:
                    out.write(f"{mapped[abs(lit)] * (-1 if lit < 0 else 1)} ")
                out.write("0\n")
        terminal = directory / "terminal.proof"
        with terminal.open("wb") as out:
            shutil.copyfileobj(proof, out)
        with terminal.open("rb") as body:
            prefix = body.read(20)
        if prefix.startswith((b"hybrid-component ", b"hybrid-branches ")):
            raise ValueError("nested bundles inside a component are invalid")
        # A purely clausal component can use DRAT even when the full input includes native XOR.
        if not any(row[0] for row in chosen) and not prefix.startswith(b"hybrid-xlrup "):
            native = False
        check_unsat_proof(sub, terminal, drat, cake, native)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("original", type=Path)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--proof", type=Path)
    group.add_argument("--witness", type=Path)
    cli.add_argument("--drat", type=Path)
    cli.add_argument("--cake", type=Path)
    cli.add_argument("--share-checker", type=Path)
    cli.add_argument("--native-xor", action="store_true")
    cli.add_argument("--assume", type=int, action="append", default=[])
    args = cli.parse_args()
    try:
        if args.witness:
            verify_model(args.original, args.witness, args.native_xor, args.assume)
            print("s VERIFIED SAT")
        else:
            check_unsat_proof(args.original, args.proof, args.drat, args.cake, args.native_xor, args.assume,
                              share_checker=args.share_checker)
            print("s VERIFIED UNSAT")
        return 0
    except (ValueError, KeyError) as error:
        print(f"s REJECTED\nc {error}")
        return 1
    except (OSError, RuntimeError, TimeoutExpired) as error:
        print(f"c CHECKER_ERROR {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
