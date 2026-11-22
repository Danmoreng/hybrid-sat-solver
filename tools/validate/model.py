"""Independently verify a SAT witness against the original DIMACS or CNF-XOR."""
import argparse
from collections import Counter
from pathlib import Path
import re

STATUSES = {"s SATISFIABLE": "SAT", "s UNSATISFIABLE": "UNSAT",
            "s UNKNOWN": "UNKNOWN", "s INDETERMINATE": "UNKNOWN"}


class IncompleteWitness(ValueError):
    pass


def formula_rows(source, native=False):
    """Yield the DIMACS dimensions followed by verified, original rows."""
    header = None
    pending = []
    clauses = 0
    xor_row = False
    integer = re.compile(r"-?[0-9]+")
    for line in source:
        fields = line.split()
        if not fields or fields[0].startswith("c"):
            continue
        if header is None:
            if len(fields) != 4 or fields[:2] != ["p", "cnf"]:
                raise ValueError("expected DIMACS header")
            if not all(re.fullmatch(r"[0-9]+", text) for text in fields[2:]):
                raise ValueError("invalid DIMACS dimensions")
            header = tuple(map(int, fields[2:]))
            if header[0] >= 2**31 - 1 or header[1] >= 2**31:
                raise ValueError("DIMACS dimensions out of range")
            yield header
            continue
        if native and fields[0] == "x" and not pending and not xor_row:
            xor_row = True
            fields = fields[1:]
        for token in fields:
            if not integer.fullmatch(token):
                raise ValueError(f"invalid literal {token!r}")
            literal = int(token)
            if literal == 0 and token.startswith("-"):
                raise ValueError(f"invalid literal {token!r}")
            if abs(literal) > header[0]:
                raise ValueError("literal outside DIMACS header")
            if literal:
                pending.append(literal)
            else:
                clauses += 1
                if clauses > header[1]:
                    raise ValueError("more constraints than declared in DIMACS header")
                yield xor_row, tuple(pending)
                pending.clear()
                xor_row = False
    if header is None or pending or xor_row or clauses != header[1]:
        raise ValueError("missing header, clause terminator or declared clauses")


def read_formula(path, native=False):
    with path.open(encoding="ascii") as source:
        rows = formula_rows(source, native)
        variables, _ = next(rows)
        return variables, list(rows)


def normalize_xor(literals):
    counts = Counter(map(abs, literals))
    support = sorted(var for var, count in counts.items() if count % 2)
    rhs = sum(literal < 0 for literal in literals) % 2 == 0
    return support, rhs


def read_status(lines):
    status_lines = [line.strip() for line in lines if line.split()[:1] == ["s"]]
    if len(status_lines) != 1 or status_lines[0] not in STATUSES:
        raise ValueError("expected exactly one recognized solver status line")
    return STATUSES[status_lines[0]]


def read_model(lines, variables, allow_omitted=False):
    status = None
    model = {}
    has_values = False
    terminated = False
    integer = re.compile(r"-?[0-9]+")
    for line in lines:
        fields = line.split()
        if fields[:1] == ["s"]:
            text = line.strip()
            if status is not None or text not in STATUSES:
                raise ValueError("expected exactly one recognized solver status line")
            status = STATUSES[text]
        if not fields or fields[0] != "v":
            continue
        has_values = True
        if terminated:
            raise ValueError("value line after model terminator")
        for token in fields[1:]:
            if terminated or not integer.fullmatch(token):
                raise ValueError("invalid token or trailing data in model")
            literal = int(token)
            if literal == 0:
                terminated = True
                continue
            variable = abs(literal)
            if variable > variables or (variable in model and model[variable] != (literal > 0)):
                raise ValueError("out-of-range or conflicting model literal")
            model[variable] = literal > 0
    # Standalone CaDiCaL omits witness lines for a formula with no clauses.
    if not terminated and (not allow_omitted or has_values):
        raise ValueError("missing model terminator")
    if status != "SAT":
        raise ValueError("output is missing SAT status")
    return model


def verify(formula, witness, native=False, assumptions=()):
    unassigned = None
    with formula.open(encoding="ascii") as source, witness.open(encoding="utf-8", errors="replace") as output:
        rows = formula_rows(source, native)
        variables, clauses = next(rows)
        model = read_model(output, variables, allow_omitted=clauses == 0)
        for index, (xor_row, clause) in enumerate(rows, 1):
            if xor_row:
                support, rhs = normalize_xor(clause)
                values = [model.get(var) for var in support]
                missing = None in values
                satisfied = not missing and bool(sum(values) % 2) == rhs
            else:
                satisfied = any(model.get(abs(literal)) == (literal > 0) for literal in clause)
                missing = not satisfied and any(abs(literal) not in model for literal in clause)
            if missing:
                if unassigned is None:
                    unassigned = index
            elif not satisfied:
                raise ValueError(f"model does not satisfy original constraint {index}")
    if unassigned is not None:
        raise IncompleteWitness(f"model leaves original constraint {unassigned} unresolved")
    for literal in assumptions:
        if not literal or abs(literal) > variables or model.get(abs(literal)) != (literal > 0):
            raise ValueError(f"model does not satisfy assumption {literal}")
    return len(model)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-xor", action="store_true")
    parser.add_argument("--assume", action="append", default=[], type=int)
    parser.add_argument("formula", type=Path)
    parser.add_argument("witness", type=Path)
    args = parser.parse_args()
    try:
        assigned = verify(args.formula, args.witness, args.native_xor, args.assume)
    except IncompleteWitness as error:
        print(f"s REJECTED\nc INCOMPLETE_MODEL {error}")
        return 1
    except ValueError as error:
        print(f"s REJECTED\nc {error}")
        return 1
    print(f"s VERIFIED SAT\nc assigned_variables {assigned}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
