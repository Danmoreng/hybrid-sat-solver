"""Independently replay source-bound signed AND sharing and a terminal clash."""
from functools import cache
from hashlib import sha256
from io import StringIO

from model import formula_rows


def verify(original, certificate, native, assumptions):
    if native or assumptions:
        raise ValueError("gate sharing certificate requires unscoped DIMACS")
    data = original.read_bytes()
    with certificate.open("r", encoding="ascii") as proof:
        if proof.readline(128) != f"hybrid-share 1 {sha256(data).hexdigest()}\n":
            raise ValueError("gate sharing source digest mismatch")
        count, first, second = map(int, proof.readline(128).split())
        rows = formula_rows(StringIO(data.decode("ascii")))
        variables, clause_count = next(rows)
        if not (0 < count < variables <= 65_536 and 0 < first < second <= clause_count):
            raise ValueError("invalid sharing certificate dimensions")
        binaries, triples, closing = set(), set(), []
        for index, (_, row) in enumerate(rows, 1):
            if len(row) == 2:
                binaries.add(tuple(sorted(row)))
            elif len(row) == 3:
                triples.add(tuple(sorted(row)))
            if index in (first, second):
                closing.append(row)

        @cache
        def complete(out, a, b):
            return (tuple(sorted((-out, a))) in binaries and tuple(sorted((-out, b))) in binaries
                    and tuple(sorted((out, -a, -b))) in triples)

        aliases = list(range(variables + 1))

        def represent(lit):
            return aliases[lit] if lit > 0 else -aliases[-lit]

        for _ in range(count):
            out, a, b, other, c, d = map(int, proof.readline(128).split())
            if (any(not 0 < abs(lit) <= variables for lit in (out, a, b, other, c, d))
                    or abs(out) == abs(other) or aliases[abs(out)] != abs(out)
                    or aliases[abs(other)] != abs(other)
                    or not complete(out, a, b) or not complete(other, c, d)
                    or sorted(map(represent, (a, b))) != sorted(map(represent, (c, d)))):
                raise ValueError("sharing step lacks matching complete AND definitions")
            aliases[abs(out)] = other if out > 0 else -other
        if proof.read(1):
            raise ValueError("trailing gate sharing certificate")
        units = [set(map(represent, row)) for row in closing]
        if (len(units) != 2 or any(len(unit) != 1 for unit in units)
                or next(iter(units[0])) != -next(iter(units[1]))):
            raise ValueError("original closing clauses do not become complementary units")
