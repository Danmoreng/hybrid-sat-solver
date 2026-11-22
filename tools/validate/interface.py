"""Check an exact annotated CNF interface projection and all admitted residual proofs."""
import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from subprocess import TimeoutExpired
import tempfile

from certificates import check_unsat_proof
from model import read_formula


@dataclass
class Partition:
    variables: int
    prefix: list
    suffix: list
    local: tuple
    interface: tuple


def partition(source, left_rows):
    variables, rows = read_formula(source)
    if not 0 < left_rows < len(rows) or left_rows > 96:
        raise ValueError("invalid bounded prefix row count")
    left = [literals for _, literals in rows[:left_rows]]
    right = [literals for _, literals in rows[left_rows:]]
    local = {abs(lit) for row in left for lit in row}
    shared = local & {abs(lit) for row in right for lit in row}
    if len(local) > 14 or not 1 <= len(shared) <= 4:
        raise ValueError("interface or local Boolean support outside limits")
    return Partition(variables, left, right, tuple(sorted(local)), tuple(sorted(shared)))


def projected_patterns(layout):
    positions = {var: k for k, var in enumerate(layout.local)}
    scope = [positions[v] for v in layout.interface]
    patterns = set()
    for mask in range(1 << len(layout.local)):
        if all(any(bool(mask & (1 << positions[abs(lit)])) == (lit > 0) for lit in row)
               for row in layout.prefix):
            patterns.add(sum(((mask >> bit) & 1) << j for j, bit in enumerate(scope)))
            if len(patterns) == 1 << len(scope):
                break
    return patterns


def verify(source, bundle, left_rows, drat, cake):
    with bundle.open(encoding="ascii") as stream:
        payload = json.load(stream)
    if (payload["version"] != 1 or payload["sha256"] != sha256(source.read_bytes()).hexdigest()
            or payload["left_rows"] != left_rows):
        raise ValueError("projection certificate source or partition mismatch")
    layout = partition(source, left_rows)
    patterns = projected_patterns(layout)
    if (payload["interface"] != list(layout.interface) or set(payload["proofs"]) != {str(p) for p in patterns}):
        raise ValueError("projection leaves do not equal the original prefix's allowed interface")
    with tempfile.TemporaryDirectory(prefix="sat-interface-check-") as tmp:
        query = Path(tmp) / "residual.cnf"
        for pattern in sorted(patterns):
            fixed = {v: bool(pattern & (1 << i)) for i, v in enumerate(layout.interface)}
            clauses = [tuple(lit for lit in row if abs(lit) not in fixed) for row in layout.suffix
                       if all(fixed.get(abs(lit)) != (lit > 0) for lit in row)]
            with query.open("w", encoding="ascii") as output:
                output.write(f"p cnf {layout.variables} {len(clauses)}\n")
                for row in clauses:
                    output.write("".join(f"{lit} " for lit in row) + "0\n")
            proof = bundle.parent / f"leaf-{pattern:02d}.proof"
            if payload["proofs"][str(pattern)] != sha256(proof.read_bytes()).hexdigest():
                raise ValueError("projection leaf proof hash mismatch")
            check_unsat_proof(query, proof, drat, cake, False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--left-rows", type=int, required=True)
    parser.add_argument("--drat", type=Path)
    parser.add_argument("--cake", type=Path)
    args = parser.parse_args()
    try:
        verify(args.source, args.bundle, args.left_rows, args.drat, args.cake)
        print("s VERIFIED UNSAT")
        return 0
    except (ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"s REJECTED\nc {error}\n")
    except (OSError, RuntimeError, TimeoutExpired) as error:
        parser.exit(2, f"c CHECKER_ERROR {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
