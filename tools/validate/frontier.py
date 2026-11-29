"""Validate a bounded component contradiction by reverse Boolean elimination."""
from functools import lru_cache
from hashlib import sha256

from model import read_formula

MAX_SCOPE = 13


@lru_cache(maxsize=512)
def relation(is_xor, signs, width):
    table = 0
    for assignment in range(1 << width):
        true = [(bool(assignment & (1 << position)) == positive) for position, positive in signs]
        valid = sum(true) % 2 if is_xor else any(true)
        if valid:
            table |= 1 << assignment
    return table


@lru_cache(maxsize=1024)
def broadcast(table, positions, width):
    """Expand a factor into the union scope, duplicating each missing coordinate."""
    filled = len(positions)
    for position in range(width):
        if position in positions:
            continue
        span = 1 << position
        mask = (1 << span) - 1
        expanded = 0
        for start in range(0, 1 << filled, span):
            chunk = (table >> start) & mask
            expanded |= (chunk | (chunk << span)) << (2 * start)
        table = expanded
        filled += 1
    return table


def contradiction(variables, rows):
    buckets = [{} for _ in range(variables + 1)]
    work = 25_000_000
    for is_xor, literals in rows:
        if not literals:
            return True
        scope = tuple(sorted({abs(lit) for lit in literals}))
        if len(scope) > MAX_SCOPE or len(literals) > 2 * MAX_SCOPE:
            raise ValueError("frontier source relation exceeds bounds")
        work -= len(literals) * (1 << len(scope))
        if work < 0:
            raise ValueError("frontier checker work limit exceeded")
        positions = {var: i for i, var in enumerate(scope)}
        signs = tuple((positions[abs(lit)], lit > 0) for lit in literals)
        bucket = buckets[scope[-1]]
        table = relation(is_xor, signs, len(scope))
        bucket[scope] = bucket[scope] & table if scope in bucket else table
    for var in range(variables, 0, -1):
        factors = buckets[var]
        if not factors:
            continue
        scope = tuple(sorted({v for support in factors for v in support}))
        if len(scope) > MAX_SCOPE:
            raise ValueError("reverse frontier exceeds scope limit")
        work -= (1 << len(scope)) * sum(map(len, factors))
        if work < 0:
            raise ValueError("frontier checker work limit exceeded")
        positions = {v: i for i, v in enumerate(scope)}
        assignments = 1 << len(scope)
        combined = (1 << assignments) - 1
        for support, allowed in factors.items():
            indices = tuple(positions[var] for var in support)
            combined &= broadcast(allowed, indices, len(scope))
            if not combined:
                return True
        half = assignments >> 1
        lower_table = (1 << half) - 1
        projection = (combined & lower_table) | (combined >> half)
        if projection != lower_table:
            reduced = scope[:-1]
            bucket = buckets[reduced[-1]]
            bucket[reduced] = bucket[reduced] & projection if reduced in bucket else projection
    return False


def verify(original, certificate, native, assumptions):
    digest = sha256(original.read_bytes()).hexdigest()
    with certificate.open("rb") as source:
        header = source.readline(256)
        versions = {f"hybrid-frontier {version} {digest}\n".encode("ascii"): version
                    for version in (1, 2)}
        if assumptions or header not in versions:
            raise ValueError("frontier proof source or scope mismatch")
        version = versions[header]
        order = source.readline(65_536) if version == 2 else None
        if source.read(1):
            raise ValueError("unexpected frontier proof payload")
    variables, rows = read_formula(original, native)
    if variables > 8192 or len(rows) > 50_000:
        raise ValueError("frontier proof source exceeds size limits")
    if version == 2:
        fields = order.split()
        if not order.endswith(b"\n") or len(fields) != variables + 2 or fields[:2] != [
                b"order", str(variables).encode("ascii")]:
            raise ValueError("invalid frontier proof order")
        permutation = list(map(int, fields[2:]))
        if set(permutation) != set(range(1, variables + 1)):
            raise ValueError("frontier proof order is not a permutation")
        rank = {var: position for position, var in enumerate(permutation, 1)}
        rows = ((is_xor, [rank[lit] if lit > 0 else -rank[-lit] for lit in literals])
                for is_xor, literals in rows)
    if not contradiction(variables, rows):
        raise ValueError("frontier proof is satisfiable")
