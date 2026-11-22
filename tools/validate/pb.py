"""Check weighted PB models, native root traces and compiled proof bridges."""
import argparse
from collections import defaultdict
from itertools import product
from math import gcd
from pathlib import Path
import subprocess
import tempfile

from cardinality import integer, literal_value
from circuit import check_compiled
from model import read_model

MAX_WEIGHT = 2**63 - 1


def read_pb(path):
    header = None
    rows = []
    for line in path.read_text(encoding="ascii").splitlines():
        fields = line.split()
        if not fields or fields[0].startswith("c"):
            continue
        if header is None:
            if len(fields) != 4 or fields[:2] != ["p", "pb"]:
                raise ValueError("expected weighted pseudo-Boolean header")
            variables, count = header = tuple(map(integer, fields[2:]))
            if not 0 <= variables < 2**31 - 1 or count < 0:
                raise ValueError("invalid pseudo-Boolean dimensions")
            continue
        if len(fields) < 3 or fields[0] not in {"<=", ">=", "="} or fields[-1] != "0":
            raise ValueError("malformed weighted pseudo-Boolean row")
        relation, bound = fields[0], integer(fields[1])
        terms = []
        for field in fields[2:-1]:
            pair = field.split(":")
            if len(pair) != 2:
                raise ValueError("expected coefficient:signed-literal")
            weight, literal = map(integer, pair)
            if weight <= 0 or not 0 < abs(literal) <= variables:
                raise ValueError("invalid weighted coefficient or literal")
            terms.append((weight, literal))
        if sum(weight for weight, _ in terms) > MAX_WEIGHT:
            raise ValueError("weighted coefficient total exceeds signed 64-bit range")
        rows.append((relation, bound, tuple(terms)))
    if header is None or len(rows) != header[1]:
        raise ValueError("weighted constraint count mismatch")
    return variables, rows


def satisfies(rows, model):
    for relation, bound, terms in rows:
        total = sum(weight for weight, literal in terms if literal_value(literal, model))
        if not {"<=": total <= bound, ">=": total >= bound, "=": total == bound}[relation]:
            return False
    return True


def bounds(terms, known):
    choices = defaultdict(lambda: [0, 0])
    for weight, literal in terms:
        choices[abs(literal)][literal > 0] += weight
    low = high = 0
    for var, values in choices.items():
        if var in known:
            low += values[known[var]]
            high += values[known[var]]
        else:
            low += min(values)
            high += max(values)
    return low, high


def impossible(row, known):
    relation, bound, terms = row
    low, high = bounds(terms, known)
    return (relation != ">=" and bound < low) or (relation != "<=" and bound > high)


def absent_adder_model(row, known):
    relation, bound, terms = row
    variables = {abs(literal) for _, literal in terms}
    if (relation != "=" or bound != 3 or len(variables) != 5
            or sorted(weight for weight, _ in terms) != [1, 1, 1, 1, 2]):
        raise ValueError("carry trace row is not an exact full-adder relation")
    known = {var: known[var] for var in variables if var in known}
    free = sorted(variables - known.keys())
    for values in product((False, True), repeat=len(free)):
        model = {**known, **dict(zip(free, values, strict=True))}
        if sum(weight for weight, literal in terms if literal_value(literal, model)) == 3:
            return False
    return True


def divided_inequality(row, direction):
    relation, bound, terms = row
    if direction not in {">=", "<="} or relation not in (direction, "="):
        raise ValueError("cut uses an unavailable original inequality orientation")
    coefficients = defaultdict(int)
    offset = 0
    for weight, literal in terms:
        coefficients[abs(literal)] += weight if literal > 0 else -weight
        if literal < 0:
            offset += weight
    sign = 1 if direction == ">=" else -1
    divisor = gcd(*coefficients.values()) or 1
    right = sign * (bound - offset)
    return {var: sign * weight // divisor for var, weight in coefficients.items()}, -(-right // divisor)


def cut_conflict(left, left_side, right, right_side, known):
    a, requires_a = divided_inequality(left, left_side)
    b, requires_b = divided_inequality(right, right_side)
    maximum = 0
    for var in a.keys() | b.keys():
        weight = a.get(var, 0) + b.get(var, 0)
        maximum += weight * known[var] if var in known else max(0, weight)
    return maximum < requires_a + requires_b


def replay(path, rows, assumptions):
    if path is None:
        return False, [], []
    with path.open(encoding="ascii") as stream:
        header = stream.readline().split()
        if len(header) != 4 or header[:2] != ["p", "pb-slack"] or header[2] not in {"1", "2", "3"}:
            raise ValueError("malformed pseudo-Boolean trace header")
        count = integer(header[3])
        if not 0 <= count <= 1_000_000:
            raise ValueError("invalid pseudo-Boolean trace length")
        known = {abs(lit): lit > 0 for lit in assumptions}
        if count and any(known[abs(lit)] != (lit > 0) for lit in assumptions):
            raise ValueError("trace starts in a contradictory scope")
        extended = header[2] != "1"
        closed, facts, clauses = False, [], []
        for index in range(count):
            fields = stream.readline().split()
            if header[2] == "3" and fields[:1] == ["cut"]:
                if len(fields) != 5 or index + 1 != count:
                    raise ValueError("malformed final pseudo-Boolean cut")
                a, side_a, b, side_b = fields[1:]
                left, right = map(integer, (a, b))
                if not 1 <= left <= len(rows) or not 1 <= right <= len(rows) or left == right:
                    raise ValueError("cut references unavailable original rows")
                if not cut_conflict(rows[left - 1], side_a, rows[right - 1], side_b, known):
                    raise ValueError("rounded inequality sum does not close the scope")
                closed = True
                continue
            if extended and fields[:1] == ["carry"]:
                if len(fields) != 4:
                    raise ValueError("malformed native carry step")
                row_id, first, second = map(integer, fields[1:])
                if not 1 <= row_id <= len(rows) or bool(first) != bool(second):
                    raise ValueError("invalid native carry row or clause")
                row = rows[row_id - 1]
                if first:
                    variables = {abs(literal) for _, literal in row[2]}
                    clause_vars = {abs(first), abs(second)}
                    if len(clause_vars) != 2 or not clause_vars <= variables or clause_vars & known.keys():
                        raise ValueError("carry clause is outside its free row variables")
                    opposite = {**known, abs(first): first < 0, abs(second): second < 0}
                    if not absent_adder_model(row, opposite):
                        raise ValueError("carry clause fails on an allowed original assignment")
                    clauses.append((first, second))
                else:
                    if index + 1 != count or not absent_adder_model(row, known):
                        raise ValueError("invalid carry contradiction")
                    closed = True
                continue
            if extended:
                if fields[:1] != ["slack"]:
                    raise ValueError("unknown pseudo-Boolean trace rule")
                fields = fields[1:]
            if len(fields) != 2:
                raise ValueError("malformed pseudo-Boolean trace step")
            row_id, literal = map(integer, fields)
            if not 1 <= row_id <= len(rows):
                raise ValueError("pseudo-Boolean trace references an absent row")
            row = rows[row_id - 1]
            if literal:
                var = abs(literal)
                if var in known or all(abs(term) != var for _, term in row[2]):
                    raise ValueError("pseudo-Boolean trace does not justify a new row literal")
                known[var] = literal < 0
                if not impossible(row, known):
                    raise ValueError("native slack step fails on its opposite assignment")
                known[var] = literal > 0
                facts.append(literal)
            else:
                if index + 1 != count or not impossible(row, known):
                    raise ValueError("invalid pseudo-Boolean trace contradiction")
                closed = True
        if stream.read().strip():
            raise ValueError("trailing pseudo-Boolean trace data")
    return closed, facts, clauses


def source_query(encoder, rows, units, clauses=()):
    def land(a, b):
        if not a or not b or a == b ^ 1:
            return 0
        if a == 1:
            return b
        if b == 1 or a == b:
            return a
        return encoder.gate("and", [a, b])

    def lor(a, b):
        return land(a ^ 1, b ^ 1) ^ 1

    def xor(a, b):
        if a < 2 or b < 2 or a // 2 == b // 2:
            return a ^ b
        return encoder.gate("xor", [a, b])

    def majority(a, b, c):
        if a < 2:
            return lor(b, c) if a else land(b, c)
        return encoder.gate("ite", [a, lor(b, c), land(b, c)])

    def signal(literal):
        return 2 * abs(literal) + (literal < 0)

    checks = [signal(literal) for literal in units]
    checks.extend(lor(signal(left), signal(right)) for left, right in clauses)
    for relation, bound, terms in rows:
        upper = sum(weight for weight, _ in terms)
        if bound < 0 or bound > upper:
            checks.append(int(relation == (">=" if bound < 0 else "<=")))
            continue
        # Independent term-by-term ripple addition of exact unsigned vectors.
        total = [0] * upper.bit_length()
        for weight, literal in terms:
            carry = 0
            term = signal(literal)
            for i, before in enumerate(total):
                digit = term if (weight >> i) & 1 else 0
                total[i] = xor(xor(before, digit), carry)
                carry = majority(before, digit, carry)

        def at_least(k):
            if k <= 0 or k > upper:
                return int(k <= 0)
            greater, equal = 0, 1
            for pos in range(len(total) - 1, -1, -1):
                bit = total[pos]
                if (k >> pos) & 1:
                    equal = land(equal, bit)
                else:
                    greater = lor(greater, land(equal, bit))
                    equal = land(equal, bit ^ 1)
            return lor(greater, equal)

        if relation != "<=":
            checks.append(at_least(bound))
        if relation != ">=":
            checks.append(at_least(bound + 1) ^ 1)
    return encoder.conjunction(checks)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--assume", type=int, action="append", default=[])
    for key in ("trace", "witness", "view", "cnf", "proof", "cadical", "drat", "cake", "work"):
        cli.add_argument("--" + key, type=Path)
    args = cli.parse_args()
    try:
        variables, rows = read_pb(args.source)
        if any(not 0 < abs(lit) <= variables for lit in args.assume):
            raise ValueError("assumption outside weighted input variables")
        closed, facts, clauses = replay(args.trace, rows, args.assume)
        if args.witness:
            with args.witness.open() as witness:
                model = read_model(witness, variables)
            if (len(model) != variables or closed or not satisfies(rows, model)
                    or not all(literal_value(lit, model) for lit in args.assume)):
                raise ValueError("model violates the original weighted constraints or scope")
            print("s VERIFIED SAT")
            return 0
        if not all((args.view, args.cnf, args.proof, args.cadical, args.drat)):
            raise ValueError("UNSAT validation needs the emitted view, CNF and proof plus exact verifier commands")

        def source(encoder):
            return 0 if closed else source_query(encoder, rows, [*args.assume, *facts], clauses)

        if args.work:
            args.work.mkdir()
            check_compiled(args, variables, source, args.work)
        else:
            with tempfile.TemporaryDirectory(prefix="sat-pb-check-") as work:
                check_compiled(args, variables, source, Path(work))
        print("s VERIFIED UNSAT")
        return 0
    except (ValueError, KeyError) as error:
        print(f"s REJECTED\nc {error}")
        return 1
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"c CHECKER_ERROR {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
