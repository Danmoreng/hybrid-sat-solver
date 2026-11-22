"""Independently evaluate AIGER queries and check their CNF/proof bridges."""
import argparse
from collections import Counter
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import subprocess
import tempfile

from model import read_formula, read_model
from xor_certificate import verify as verify_xor


@dataclass
class Graph:
    inputs: list
    outputs: list
    gates: dict


def integer(token):
    if not token.isdigit():
        raise ValueError("invalid unsigned circuit integer")
    return int(token)


def row(stream, length):
    fields = stream.readline().split()
    if len(fields) != length:
        raise ValueError("truncated or malformed circuit row")
    return list(map(integer, fields))


def delta(stream):
    value = 0
    for shift in range(0, 35, 7):
        byte = stream.read(1)
        if not byte:
            break
        digit = byte[0]
        value |= (digit & 127) << shift
        if digit < 128 and value < 2**32:
            return value
    raise ValueError("malformed binary AIGER delta")


def topological(inputs, definitions):
    known = {0, *inputs}
    ordered = {}
    for start in definitions:
        stack = [(start, False)]
        active = set()
        while stack:
            node, expanded = stack.pop()
            if node in known:
                continue
            if expanded:
                ordered[node] = definitions[node]
                known.add(node)
                active.remove(node)
                continue
            if node in active or node not in definitions:
                raise ValueError("cyclic or undefined circuit signal")
            active.add(node)
            stack.append((node, True))
            operation, inputs = definitions[node]
            stack.extend((lit & ~1, False) for lit in inputs)
    return ordered, known


def read_aiger(path):
    stream = BytesIO(path.read_bytes())
    header = stream.readline().split()
    if not 6 <= len(header) <= 10 or header[0] not in {b"aag", b"aig"}:
        raise ValueError("invalid AIGER header")
    maximum, ninputs, latches, noutputs, nands, *properties = list(map(integer, header[1:]))
    binary = header[0] == b"aig"
    if (latches or any(properties) or maximum >= 2**31 - 1 or maximum < ninputs + nands
            or binary and maximum != ninputs + nands):
        raise ValueError("unsupported AIGER interface or invalid header sizes")
    # AIGER needs at least one byte per output and two delta bytes per binary gate.
    if noutputs + nands > len(stream.getbuffer()):
        raise ValueError("truncated AIGER graph")
    inputs = list(range(2, 2 * ninputs + 1, 2)) if binary else [row(stream, 1)[0] for _ in range(ninputs)]
    if len(set(inputs)) != ninputs or any(lit < 2 or lit & 1 or lit // 2 > maximum for lit in inputs):
        raise ValueError("invalid AIGER input")
    outputs = [row(stream, 1)[0] for _ in range(noutputs)]
    definitions = {}
    for index in range(nands):
        if binary:
            lhs = 2 * (ninputs + index + 1)
            a = lhs - delta(stream)
            b = a - delta(stream)
            if not 0 <= b <= a < lhs:
                raise ValueError("invalid AIGER gate deltas")
        else:
            lhs, a, b = row(stream, 3)
        if not lhs or lhs & 1 or lhs in definitions or max(lhs, a, b) // 2 > maximum:
            raise ValueError("invalid AIGER AND")
        definitions[lhs] = ("and", [a, b])
    if set(inputs) & definitions.keys():
        raise ValueError("multiply defined input or gate")
    for line in stream:
        line = line.strip()
        if line == b"c":
            break
        if line:
            symbol, sep, _ = line.partition(b" ")
            if not sep or symbol[:1] not in (b"i", b"o") or integer(symbol[1:]) >= (
                    ninputs if symbol[:1] == b"i" else noutputs):
                raise ValueError("unsupported AIGER symbol or extension")
    sorted_gates, known = topological(inputs, definitions)
    if any(lit & ~1 not in known for lit in outputs):
        raise ValueError("undefined circuit output")
    return Graph(inputs, outputs, sorted_gates)


def read_view(path):
    with path.open("rb") as source:
        header = source.readline().split()
        if len(header) != 5 or header[:2] != [b"p", b"hc"]:
            raise ValueError("invalid transformed circuit view")
        ninputs, noutputs, ngates = map(integer, header[2:])
        if noutputs != 1 or ninputs + ngates >= 2**31 - 1:
            raise ValueError("invalid transformed circuit dimensions")
        inputs = list(range(2, 2 * ninputs + 1, 2))
        output = row(source, 1)[0]
        gates = {}
        for lhs in range(2 * (ninputs + 1), 2 * (ninputs + ngates + 1), 2):
            fields = source.readline().split()
            if not fields or fields[0] not in (b"and", b"xor", b"ite"):
                raise ValueError("unknown transformed gate")
            op, args = fields[0].decode("ascii"), list(map(integer, fields[1:]))
            if len(args) != (3 if op == "ite" else 2) or any(lit >= lhs for lit in args):
                raise ValueError("non-topological transformed view")
            gates[lhs] = (op, args)
        if source.read().strip() or output >= 2 * (ninputs + ngates + 1):
            raise ValueError("invalid transformed circuit output or trailing data")
    return Graph(inputs, [output], gates)


def evaluate(graph, assignment):
    value = {0: False, **dict(zip(graph.inputs, assignment, strict=True))}
    def get(lit):
        return value[lit & ~1] ^ bool(lit & 1)
    for lhs, (op, args) in graph.gates.items():
        data = [get(lit) for lit in args]
        if op == "and":
            value[lhs] = all(data)
        elif op == "xor":
            value[lhs] = data[0] != data[1]
        else:
            value[lhs] = data[1] if data[0] else data[2]
    return [get(lit) for lit in graph.outputs]


def validate_query(left, right, expected, assumptions):
    if any(not lit or abs(lit) > len(left.inputs) for lit in assumptions):
        raise ValueError("circuit assumption outside primary inputs")
    if right:
        if len(left.inputs) != len(right.inputs) or len(left.outputs) != len(right.outputs) or expected:
            raise ValueError("incompatible miter input or outputs")
    elif not expected or any(index >= len(left.outputs) for index, _ in expected):
        raise ValueError("missing or invalid output assertion")


def query_value(left, right, expected, assumptions, assignment):
    if not all(assignment[abs(lit) - 1] == (lit > 0) for lit in assumptions):
        return False
    outputs = evaluate(left, assignment)
    if right:
        return outputs != evaluate(right, assignment)
    return all(outputs[index] == value for index, value in expected)


class CNF:
    def __init__(self, inputs):
        self.inputs = self.variables = inputs
        self.clauses = []

    def clause(self, *signals):
        if 1 not in signals:
            self.clauses.append(tuple(-(signal // 2) if signal & 1 else signal // 2
                                      for signal in signals if signal))

    def gate(self, op, inputs):
        self.variables += 1
        z = self.variables * 2
        a, b, *rest = inputs
        if op == "and":
            self.clause(z ^ 1, a)
            self.clause(z ^ 1, b)
            self.clause(a ^ 1, b ^ 1, z)
        elif op == "xor":
            for x, y in ((0, 0), (0, 1), (1, 0), (1, 1)):
                self.clause(a ^ x, b ^ y, z ^ (1 ^ x ^ y))
        else:
            for condition, branch in ((a, b), (a ^ 1, rest[0])):
                self.clause(condition ^ 1, branch, z ^ 1)
                self.clause(condition ^ 1, branch ^ 1, z)
        return z

    def append(self, graph):
        if len(graph.inputs) != self.inputs:
            raise ValueError("view changes the primary input interface")
        signals = {0: 0, **dict(zip(graph.inputs, range(2, 2 * self.inputs + 1, 2), strict=True))}
        def translate(lit):
            return signals[lit & ~1] ^ (lit & 1)
        for lhs, (op, inputs) in graph.gates.items():
            signals[lhs] = self.gate(op, [translate(lit) for lit in inputs])
        return [translate(lit) for lit in graph.outputs]

    def conjunction(self, terms):
        if not terms:
            return 1
        result = terms[0]
        for term in terms[1:]:
            result = self.gate("and", [result, term])
        return result

    def write(self, path):
        with path.open("w", encoding="ascii") as out:
            out.write(f"p cnf {self.variables} {len(self.clauses)}\n")
            for clause in self.clauses:
                out.write("".join(f"{lit} " for lit in clause) + "0\n")


def parsed_assertion(text):
    parts = text.split("=")
    if len(parts) != 2 or parts[1] not in ("0", "1"):
        raise ValueError("expected INDEX=BIT")
    return integer(parts[0]), parts[1] == "1"


def check_drat(checker, cnf, proof):
    result = subprocess.run([str(checker), str(cnf), str(proof)], capture_output=True, text=True, timeout=30)
    messages = {line.strip() for line in result.stdout.splitlines()}
    trivial = result.returncode == 1 and "c trivial UNSAT" in messages
    if "s VERIFIED" not in messages or "s NOT VERIFIED" in messages or (result.returncode and not trivial):
        raise ValueError("DRAT checker rejected certificate. " + result.stdout.strip())


def check_unsat(args, left, right, expected, work):
    def source(equivalence):
        left_out = equivalence.append(left)
        if right:
            right_out = equivalence.append(right)
            agreements = [equivalence.gate("xor", [a, b]) ^ 1
                          for a, b in zip(left_out, right_out, strict=True)]
            required = [equivalence.conjunction(agreements) ^ 1]
        else:
            required = [left_out[index] ^ (not value) for index, value in expected]
        required.extend(2 * abs(lit) + (lit < 0) for lit in args.assume)
        return equivalence.conjunction(required)
    check_compiled(args, len(left.inputs), source, work)


def check_encoding(args, inputs):
    target = read_view(args.view)
    target_cnf = CNF(inputs)
    target_cnf.clause(target.outputs[0] if target.outputs[0] < 2 else target_cnf.append(target)[0])
    actual_n, actual = read_formula(args.cnf)
    counts = lambda clauses: Counter(tuple(sorted(row)) for row in clauses)
    if actual_n != target_cnf.variables or counts(target_cnf.clauses) != counts(lits for _, lits in actual):
        raise ValueError("emitted CNF does not encode the transformed query view")

    return target


def check_compiled(args, inputs, source, work):
    target = check_encoding(args, inputs)
    equivalence = CNF(inputs)
    source_query = source(equivalence)
    transformed = equivalence.append(target)[0]
    equivalence.clause(source_query, transformed)
    equivalence.clause(source_query ^ 1, transformed ^ 1)
    miter, bridge = work / "equivalence.cnf", work / "equivalence.drat"
    equivalence.write(miter)
    proc = subprocess.run([str(args.cadical), "-q", str(miter), str(bridge)],
                          capture_output=True, text=True, timeout=15)
    (work / "equivalence.stdout").write_text(proc.stdout)
    (work / "equivalence.stderr").write_text(proc.stderr)
    if proc.returncode == 10:
        raise ValueError("transformed and original queries have a counterexample")
    if proc.returncode != 20:
        raise RuntimeError(f"equivalence solver exited {proc.returncode}")
    check_drat(args.drat, miter, bridge)
    check_terminal(args)


def check_terminal(args):
    with args.proof.open("rb") as proof:
        hybrid = proof.read(13) == b"hybrid-xlrup "
    if hybrid:
        if not args.cake:
            raise ValueError("hybrid certificates require --cake")
        verify_xor(args.cnf, args.proof, args.cake, False, [])
    else:
        check_drat(args.drat, args.cnf, args.proof)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--miter", type=Path)
    cli.add_argument("--expect", action="append", default=[])
    cli.add_argument("--assume", type=int, action="append", default=[])
    cli.add_argument("--witness", type=Path)
    for key in ("view", "cnf", "proof", "cadical", "drat", "cake", "work"):
        cli.add_argument("--" + key, type=Path)
    args = cli.parse_args()
    try:
        left = read_aiger(args.source)
        right = read_aiger(args.miter) if args.miter else None
        expected = [parsed_assertion(text) for text in args.expect]
        validate_query(left, right, expected, args.assume)
        if args.witness:
            model = read_model(args.witness.read_text().splitlines(), len(left.inputs))
            assignment = [model[index] for index in range(1, len(left.inputs) + 1)]
            if not query_value(left, right, expected, args.assume, assignment):
                raise ValueError("assignment falsifies the original circuit query")
            print("s VERIFIED SAT")
            return 0
        if not all((args.view, args.cnf, args.proof, args.cadical, args.drat)):
            raise ValueError("UNSAT validation requires --view, --cnf, --proof, --cadical and --drat")
        if args.work:
            args.work.mkdir()
            check_unsat(args, left, right, expected, args.work)
        else:
            with tempfile.TemporaryDirectory(prefix="sat-circuit-check-") as work:
                check_unsat(args, left, right, expected, Path(work))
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
