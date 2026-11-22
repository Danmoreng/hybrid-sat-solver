"""Check original signed cardinality relations by integer counting and proofs."""
import argparse
from pathlib import Path
import re
from subprocess import TimeoutExpired
import tempfile

from circuit import check_compiled
from model import read_model


def integer(text):
    if not re.fullmatch(r"-?[0-9]+", text):
        raise ValueError("invalid cardinality integer")
    result = int(text)
    if not -2**63 <= result < 2**63:
        raise ValueError("out-of-range cardinality integer")
    return result


def read_cardinality(path):
    header = None
    constraints = []
    for text in path.read_text().splitlines():
        fields = text.split()
        if not fields or fields[0].startswith("c"):
            continue
        if header is None:
            if len(fields) != 4 or fields[:2] != ["p", "card"]:
                raise ValueError("invalid cardinality header")
            variables, count = header = tuple(map(integer, fields[2:]))
            if not 0 <= variables < 2**31 - 1 or count < 0:
                raise ValueError("invalid cardinality dimensions")
        else:
            relation, bound, *lits = fields
            if relation not in {"<=", ">=", "="} or not lits:
                raise ValueError("invalid cardinality relation")
            literals = tuple(map(integer, lits))
            if literals[-1] != 0 or lits[-1].startswith("-") or any(
                    not 0 < abs(literal) <= variables for literal in literals[:-1]):
                raise ValueError("invalid signed count literal")
            constraints.append((relation, integer(bound), literals[:-1]))
    if header is None or count != len(constraints):
        raise ValueError("cardinality relation count mismatch")
    return variables, constraints


def literal_value(lit, model):
    return model[abs(lit)] == (lit > 0)


def satisfies(constraints, model):
    for relation, bound, literals in constraints:
        count = sum(literal_value(lit, model) for lit in literals)
        if not {"<=": count <= bound, ">=": count >= bound, "=": count == bound}[relation]:
            return False
    return True


def source_query(encoder, constraints):
    # Independent unoptimized count recurrence, using an explicit ITE for every reachable state.
    required = []
    for relation, bound, literals in constraints:
        if bound < 0 or bound > len(literals):
            required.append(int(relation == (">=" if bound < 0 else "<=")))
            continue
        cutoff = min(len(literals), bound + (relation != ">="))
        previous = [1] + [0] * cutoff
        for size, literal in enumerate(literals, 1):
            bit = 2 * abs(literal) + (literal < 0)
            after = previous[:]
            for k in range(1, min(size, cutoff) + 1):
                after[k] = encoder.gate("ite", [bit, previous[k - 1], previous[k]])
            previous = after
        at_least = previous[bound]
        at_most = previous[bound + 1] ^ 1 if bound + 1 <= cutoff else 1
        if relation == "=":
            required.extend([at_least, at_most])
        else:
            required.append(at_least if relation == ">=" else at_most)
    return encoder.conjunction(required)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--assume", action="append", default=[], type=int)
    cli.add_argument("--witness", type=Path)
    for key in ("view", "cnf", "proof", "cadical", "drat", "cake", "work"):
        cli.add_argument("--" + key, type=Path)
    args = cli.parse_args()
    try:
        variables, constraints = read_cardinality(args.source)
        if any(not 0 < abs(lit) <= variables for lit in args.assume):
            raise ValueError("assumption outside cardinality variables")
        constraints.extend(("=", 1, (lit,)) for lit in args.assume)
        if args.witness:
            model = read_model(args.witness.read_text().splitlines(), variables)
            if not all(i in model for i in range(1, variables + 1)) or not satisfies(constraints, model):
                raise ValueError("model violates original integer count")
            print("s VERIFIED SAT")
            return 0
        if not all((args.view, args.cnf, args.proof, args.cadical, args.drat)):
            raise ValueError("UNSAT validation requires --view, --cnf, --proof, --cadical and --drat")
        def source(encoder):
            return source_query(encoder, constraints)
        if args.work:
            args.work.mkdir()
            check_compiled(args, variables, source, args.work)
        else:
            with tempfile.TemporaryDirectory(prefix="sat-card-check-") as work:
                check_compiled(args, variables, source, Path(work))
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
