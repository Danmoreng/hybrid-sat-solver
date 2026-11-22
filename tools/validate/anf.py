"""Independent Boolean ANF evaluation, inference replay and certified CNF bridge."""
import argparse
from pathlib import Path
import re
from subprocess import TimeoutExpired

from circuit import Graph, check_encoding, check_terminal, read_view
from model import read_model

CONSTANT = frozenset()
ONE = frozenset({CONSTANT})
ZERO = frozenset()


def read_anf(path):
    highest = 0
    equations = []
    for raw in path.read_text().splitlines():
        if not raw.strip() or raw.lstrip().startswith("c"):
            continue
        terms = set()
        for term in re.split(r"\+", "".join(raw.split())):
            factors = set()
            zero = False
            for factor in re.split(r"\*", term):
                if factor == "0":
                    zero = True
                elif factor != "1":
                    match = re.fullmatch(r"x(?:([0-9]+)|\(([0-9]+)\))", factor)
                    if not match:
                        raise ValueError("invalid ANF factor")
                    var = int(match[1] or match[2]) + 1
                    if var >= 2**31 - 1:
                        raise ValueError("ANF variable out of range")
                    highest = max(highest, var)
                    factors.add(var)
            if not zero:
                terms ^= {frozenset(factors)}
        equations.append(frozenset(terms))
    return highest, equations


def scoped(variables, equations, assumptions):
    rows = list(equations)
    for lit in assumptions:
        if not 0 < abs(lit) <= variables:
            raise ValueError("assumption outside ANF variable range")
        row = frozenset({frozenset({abs(lit)})})
        rows.append(row ^ ONE if lit > 0 else row)
    return rows


def satisfies(equations, assignment):
    return all(sum(all(assignment[index] for index in term) for term in polynomial) % 2 == 0
               for polynomial in equations)


def ordered(polynomial):
    return sorted((tuple(sorted(term)) for term in polynomial), key=lambda term: (-len(term), term))


def product(left, right):
    out = set()
    for x in left:
        for y in right:
            out ^= {x | y}
    return frozenset(out)


def substitute(row, variable, linear):
    value = linear ^ {frozenset({variable})}
    result = set()
    for term in row:
        if variable in term:
            for replacement in value:
                result ^= {(term - {variable}) | replacement}
        else:
            result ^= {term}
    return frozenset(result)


class Structure:
    def __init__(self, variables):
        self.inputs = list(range(2, 2 * variables + 1, 2))
        self.gates = {}
        self.output = 1
        self.products = {}

    def gate(self, op, *args):
        node = 2 * (len(self.inputs) + len(self.gates) + 1)
        self.gates[node] = (op, list(args))
        return node

    def monomial(self, term):
        if not term:
            return 1
        if term in self.products:
            return self.products[term]
        value = 2 * term[0]
        for var in term[1:]:
            value = self.gate("and", value, 2 * var)
        if len(term) > 1:
            self.products[term] = value
        return value

    def satisfied(self, polynomial):
        value = 0
        for term in ordered(polynomial):
            lit = self.monomial(term)
            value = value ^ lit if min(value, lit) < 2 else self.gate("xor", value, lit)
        return value ^ 1

    def require(self, needed):
        if self.output and needed != 1:
            if needed == 0 or self.output == 1:
                self.output = needed
            else:
                self.output = self.gate("and", self.output, needed)

    def graph(self):
        return Graph(self.inputs, [self.output], self.gates)


def encode(variables, equations, factors=None):
    structure = Structure(variables)
    for index, equation in enumerate(equations):
        if factors and index in factors:
            left, right = factors[index]
            a, b = structure.satisfied(left), structure.satisfied(right)
            structure.require(structure.gate("and", a ^ 1, b ^ 1) ^ 1)
        else:
            structure.require(structure.satisfied(equation))
    return structure


def circuit_equations(structure):
    def signal(lit):
        term = frozenset({frozenset({lit // 2})}) if lit > 1 else ZERO
        return term ^ ONE if lit & 1 else term

    rows = []
    for lhs, (op, args) in structure.gates.items():
        a, b = (signal(lit) for lit in args[:2])
        row = product(a, b) if op == "and" else a ^ b
        if op == "ite":
            row = product(a, b) ^ product(a ^ ONE, signal(args[2]))
        rows.append(row ^ signal(lhs))
    return rows + [signal(structure.output) ^ ONE]


def parse_row(tokens):
    rule, a, b, var, nterms = [next(tokens) for _ in range(5)]
    actual = []
    for _ in range(nterms):
        width = next(tokens)
        actual.append(tuple(next(tokens) for _ in range(width)))
    polynomial = frozenset(map(frozenset, actual))
    if next(tokens, None) is not None or actual != ordered(polynomial):
        raise ValueError("noncanonical trace polynomial")
    return rule, a, b, var, polynomial


def verify_factors(source, header, view, original):
    if original is None or len(header) != 4 or not header[3].isdecimal():
        raise ValueError("factor trace requires scoped native ANF input")
    variables, equations = original
    count = int(header[3])
    if count > min(4096, len(equations)):
        raise ValueError("too many factor records")
    factors = {}
    last = -1
    for _ in range(count):
        fields = source.readline().split()
        if not fields or any(not field.isdecimal() for field in fields):
            raise ValueError("invalid factor record")
        tokens = iter(map(int, fields))
        index = next(tokens)
        if not last < index < min(len(equations), 4096):
            raise ValueError("invalid factor source row")
        last = index
        sides, supports = [], []
        for _ in range(2):
            length = next(tokens)
            if not 2 <= length <= 33:
                raise ValueError("factor side exceeds limits")
            sequence = [next(tokens) for _ in range(length)]
            support = sequence[:-1] if sequence[-1] == 0 else sequence
            if (not 2 <= len(support) <= 32 or support != sorted(set(support))
                    or not 1 <= support[0] <= support[-1] <= variables):
                raise ValueError("invalid affine factor support")
            supports.append(set(support))
            sides.append(frozenset(frozenset({var}) if var else CONSTANT for var in sequence))
        left, right = sides
        if (next(tokens, None) is not None or supports[0] & supports[1]
                or product(left, right) != equations[index]):
            raise ValueError("factor product differs from the original equation")
        factors[index] = (left, right)
    if source.read().strip() or encode(variables, equations, factors).graph() != read_view(view):
        raise ValueError("factor trace and emitted circuit disagree")
    return count


def verify_trace(trace, view, original=None):
    with trace.open() as source:
        header = source.readline().split()
        if header[:3] == ["p", "anf-factor", "1"]:
            return verify_factors(source, header, view, original)
        if len(header) != 8 or header[:3] != ["p", "anf-trace", "1"]:
            raise ValueError("invalid ANF trace header")
        base_nodes, base_output, source_count, records, facts = map(int, header[3:])
        actual = read_view(view)
        if not len(actual.inputs) < base_nodes <= len(actual.inputs) + len(actual.gates) + 1:
            raise ValueError("invalid ANF source shape")
        if not 0 <= base_output < 2 * base_nodes or not 0 <= source_count <= records or not 0 <= facts <= records:
            raise ValueError("invalid ANF trace origin")
        if original is None:
            base = Structure(len(actual.inputs))
            base.gates = {node: gate for node, gate in actual.gates.items() if node < 2 * base_nodes}
            base.output = base_output
            rows = circuit_equations(base)
            variables = base_nodes - 1
        else:
            variables, rows = original
            base = encode(variables, rows)
        if len(base.gates) + len(base.inputs) + 1 != base_nodes or base.output != base_output:
            raise ValueError("trace base does not encode the original system")
        if source_count != len(rows) and (source_count or records or facts):
            raise ValueError("missing original equations in trace")
        known = []
        for index in range(records):
            item = source.readline().split()
            if not item or any(not word.isdecimal() for word in item):
                raise ValueError("invalid ANF trace row")
            rule, a, b, var, polynomial = parse_row(iter(map(int, item)))
            if any(not 1 <= v <= variables for term in polynomial for v in term):
                raise ValueError("out-of-range ANF trace term")
            if index < source_count:
                if (rule, a, b, var) != (0, 0, 0, 0):
                    raise ValueError("incorrect source derivation")
                derived = rows[index]
            elif rule == 1 and a < index and b < index and not var:
                derived = known[a] ^ known[b]
            elif rule == 2 and a < index and b < index and var and all(
                    len(term) <= 1 for term in known[b]) and frozenset({var}) in known[b]:
                derived = substitute(known[a], var, known[b])
            elif rule == 3 and a < index and b == 0 and var and len(known[a]) == 2 and CONSTANT in known[a]:
                monomial = next(iter(known[a] - ONE))
                if var not in monomial:
                    raise ValueError("unit outside product")
                derived = frozenset({frozenset({var}), CONSTANT})
            elif rule == 4 and a < index and b == 0 and 1 <= var <= variables:
                derived = product(known[a], frozenset({frozenset({var})}))
            else:
                raise ValueError("unknown or unjustified ANF trace step")
            if derived != polynomial:
                raise ValueError("ANF derivation does not reproduce the recorded equation")
            known.append(polynomial)
        for _ in range(facts):
            index = int(source.readline())
            if not 0 <= index < len(known) or any(len(term) > 1 for term in known[index]):
                raise ValueError("invalid ANF learned constraint")
            base.require(base.satisfied(known[index]))
        if source.read().strip() or base.graph() != actual:
            raise ValueError("learned equations and emitted circuit disagree")
        return facts


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--assume", action="append", default=[], type=int)
    cli.add_argument("--witness", type=Path)
    cli.add_argument("--trace", type=Path)
    cli.add_argument("--circuit-trace-only", action="store_true")
    for key in ("view", "cnf", "proof", "drat", "cake"):
        cli.add_argument("--" + key, type=Path)
    args = cli.parse_args()
    try:
        if args.circuit_trace_only:
            print(f"s VERIFIED ANF {verify_trace(args.trace, args.view)}")
            return 0
        variables, original = read_anf(args.source)
        rows = scoped(variables, original, args.assume)
        if args.trace:
            print(f"c verified_anf_facts {verify_trace(args.trace, args.view, (variables, rows))}")
        if args.witness:
            model = read_model(args.witness.read_text().splitlines(), variables)
            if not all(var in model for var in range(1, variables + 1)) or not satisfies(rows, model):
                raise ValueError("witness violates original ANF")
            print("s VERIFIED SAT")
            return 0
        if not all((args.view, args.cnf, args.proof, args.drat)):
            raise ValueError("UNSAT validation requires --view, --cnf, --proof and --drat")
        target = check_encoding(args, variables)
        if not args.trace and target != encode(variables, rows).graph():
            raise ValueError("source encoding differs without a checked ANF trace")
        check_terminal(args)
        print("s VERIFIED UNSAT")
        return 0
    except (ValueError, StopIteration, KeyError) as error:
        print(f"s REJECTED\nc {error}")
        return 1
    except (OSError, RuntimeError, TimeoutExpired) as error:
        print(f"c CHECKER_ERROR {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
