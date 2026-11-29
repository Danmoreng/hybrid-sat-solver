"""Bind an affine contradiction to original native XOR rows and unit clauses."""
from hashlib import sha256
from io import StringIO

from model import formula_rows, normalize_xor


def verify(original, proof, native, assumptions):
    if not native or proof.stat().st_size > 2 * 1024**2:
        raise ValueError("invalid affine certificate size or source format")
    data = original.read_bytes()
    with proof.open(encoding="ascii") as trace:
        if trace.readline().split() != ["hybrid-affine", "1", sha256(data).hexdigest()]:
            raise ValueError("affine proof source mismatch")
        if trace.readline().split() != ["assumptions", str(len(assumptions)), *map(str, assumptions)]:
            raise ValueError("affine proof scope mismatch")
        fields = trace.readline().split()
        if len(fields) < 3 or fields[0] != "origins" or fields[1] != str(len(fields) - 2) or trace.read(1):
            raise ValueError("invalid affine origins")
        origins = list(map(int, fields[2:]))
    original_rows = formula_rows(StringIO(data.decode("ascii")), True)
    variables, _ = next(original_rows)
    if variables > 32_768 or any(not lit or abs(lit) > variables for lit in assumptions):
        raise ValueError("invalid affine source dimensions or assumptions")
    equations, units = [], []
    occurrences = 0
    for is_xor, row in original_rows:
        occurrences += 1 + len(row)
        if occurrences > 550_000:
            raise ValueError("affine source exceeds its occurrence cap")
        if is_xor:
            equations.append(normalize_xor(row))
        elif len(row) == 1:
            units.append(([abs(row[0])], row[0] > 0))
        else:
            raise ValueError("affine certificate for a non-unit CNF clause")
    equations.extend(units)
    equations.extend(([abs(lit)], lit > 0) for lit in assumptions)
    if origins != sorted(set(origins)) or any(not 1 <= origin <= len(equations) for origin in origins):
        raise ValueError("invalid or non-distinct affine origin")
    total, support = False, set()
    for index in origins:
        variables, rhs = equations[index - 1]
        total ^= rhs
        support.symmetric_difference_update(variables)
    if support or not total:
        raise ValueError("selected affine origins do not yield an odd zero row")
