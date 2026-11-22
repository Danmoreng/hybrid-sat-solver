"""Check original disjunctions of parity equations and a CNF proof bridge."""
import argparse
from collections import Counter
from pathlib import Path
import re
from subprocess import TimeoutExpired

from circuit import Graph, check_encoding, check_terminal, read_view
from model import read_model

TRUE = (((), False),)
ATOM = re.compile(r"-?[0-9]+(?:\+[0-9]+)*")


def canonical(atoms):
    atoms = set(atoms)
    if ((), False) in atoms or any((variables, not rhs) in atoms for variables, rhs in atoms):
        return TRUE
    atoms.discard(((), True))
    return tuple(sorted(atoms))


def read_xnf(source):
    variables = expected = None
    clauses = []
    with source.open(encoding="ascii") as content:
        for line in content:
            row = line.split()
            if not row or row[0].startswith("c"):
                continue
            if variables is None:
                if (len(row) != 4 or row[0] != "p" or row[1] not in {"cnf", "xnf"}
                        or not all(re.fullmatch(r"[0-9]+", value) for value in row[2:])):
                    raise ValueError("invalid XNF header")
                variables, expected = map(int, row[2:])
                if variables >= 2**31 - 2 or expected >= 2**31 - 1:
                    raise ValueError("XNF dimensions out of range")
                continue
            if row[-1] != "0" or len(clauses) >= expected:
                raise ValueError("invalid XNF clause termination or count")
            atoms = []
            for token in row[:-1]:
                if not ATOM.fullmatch(token):
                    raise ValueError("invalid XNF atom")
                counts = Counter(int(item) for item in token.lstrip("-").split("+"))
                if not all(0 < var <= variables for var in counts):
                    raise ValueError("XNF atom outside source range")
                atoms.append((tuple(sorted(var for var, count in counts.items() if count % 2)),
                              not token.startswith("-")))
            clauses.append(canonical(atoms))
    if variables is None or len(clauses) != expected:
        raise ValueError("XNF clause count mismatch")
    return variables, clauses


def valid(clauses, assignment):
    return all(any(sum(assignment[var] for var in support) % 2 == rhs for support, rhs in row)
               for row in clauses)


def replay(trace, clauses):
    with trace.open(encoding="ascii") as source:
        header = source.readline().split()
        if len(header) != 4 or header[:3] != ["p", "xnf-resolution", "1"]:
            raise ValueError("invalid XNF resolution header")
        count = int(header[3])
        if not 0 <= count <= 128:
            raise ValueError("invalid XNF resolution count")
        for _ in range(count):
            a, b, first, second = map(int, source.readline().split())
            if not 0 <= a < b < len(clauses) or not 0 <= first < len(clauses[a]) or not 0 <= second < len(clauses[b]):
                raise ValueError("invalid XNF resolution parent or atom")
            left, right = clauses[a], clauses[b]
            old, opposite = left[first], right[second]
            if old != (opposite[0], not opposite[1]):
                raise ValueError("XNF resolution parents lack complementary parities")
            result = canonical(left[:first] + left[first + 1:] + right[:second] + right[second + 1:])
            if result == TRUE or len(result) > 3:
                raise ValueError("invalid bounded XNF resolvent")
            clauses.append(result)
        if source.read().strip():
            raise ValueError("trailing XNF resolution records")


def encode(variables, clauses, shared):
    graph = Graph(list(range(2, 2 * variables + 1, 2)), [1], {})
    definitions = {}

    def gate(op, a, b):
        wire = 2 * (variables + len(graph.gates) + 1)
        graph.gates[wire] = (op, [a, b])
        return wire

    for row in clauses:
        disjunction = 0
        for support, rhs in row:
            if shared and support in definitions:
                value = definitions[support]
            else:
                value = 2 * support[0] if support else 0
                for var in support[1:]:
                    value = gate("xor", value, 2 * var)
                if shared:
                    definitions[support] = value
            literal = value ^ (not rhs)
            disjunction = gate("and", disjunction ^ 1, literal ^ 1) ^ 1 if disjunction else literal
        previous = graph.outputs[0]
        if previous and disjunction != 1:
            graph.outputs[0] = gate("and", previous, disjunction) if previous != 1 and disjunction else disjunction
    return graph


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--mode", choices=("separate", "shared", "resolve"), default="shared")
    parser.add_argument("--assume", type=int, action="append", default=[])
    for key in ("witness", "trace", "view", "cnf", "proof", "drat", "cake"):
        parser.add_argument(f"--{key}", type=Path)
    args = parser.parse_args()
    try:
        variables, original = read_xnf(args.source)
        if any(not 0 < abs(lit) <= variables for lit in args.assume):
            raise ValueError("XNF assumption outside source range")
        original.extend((((abs(lit),), lit > 0),) for lit in args.assume)
        expanded = original.copy()
        if args.mode == "resolve":
            if args.trace is None:
                raise ValueError("XNF resolution needs its source trace")
            replay(args.trace, expanded)
        elif args.trace is not None:
            raise ValueError("trace supplied for nonresolving XNF mode")
        expected = None
        if args.view:
            expected = encode(variables, expanded, args.mode != "separate")
            if read_view(args.view) != expected:
                raise ValueError("emitted definitions differ from the original and trace")
        if args.witness:
            model = read_model(args.witness.read_text().splitlines(), variables)
            if len(model) != variables or not valid(original, model):
                raise ValueError("witness violates original XNF")
            print("s VERIFIED SAT")
            return 0
        if not all((args.view, args.cnf, args.proof, args.drat)):
            raise ValueError("XNF UNSAT requires view, CNF and proof artifacts")
        if check_encoding(args, variables) != expected:
            raise ValueError("incorrect XNF CNF bridge")
        check_terminal(args)
        print("s VERIFIED UNSAT")
        return 0
    except (ValueError, KeyError) as error:
        parser.exit(1, f"s REJECTED\nc {error}\n")
    except (OSError, RuntimeError, TimeoutExpired) as error:
        parser.exit(2, f"c CHECKER_ERROR {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
