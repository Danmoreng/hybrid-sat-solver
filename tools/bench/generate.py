"""Materialize the smoke CNF and paired native XOR inputs with reproducible hashes."""
import argparse
from itertools import combinations, product
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import ROOT, capture, sha256


def pigeonhole(holes):
    rows = [list(range(first, first + holes))
            for first in range(1, holes * (holes + 1), holes)]
    return rows + [[-left, -right] for column in zip(*rows) for left, right in combinations(column, 2)]


def encode(variables, clauses, xors=()):
    def row(literals):
        return "".join(f"{literal} " for literal in literals) + "0\n"

    return (f"p cnf {variables} {len(clauses) + len(xors)}\n"
            + "".join(row(clause) for clause in clauses)
            + "".join("x " + row(values if rhs else [-values[0], *values[1:]]) for values, rhs in xors))


def generate_case(spec):
    kind = spec["kind"]
    variables = spec.get("variables")
    clauses = []
    xors = []
    if kind == "literal":
        clauses = spec["clauses"]
    elif kind == "pigeonhole":
        holes = spec["holes"]
        variables = holes * (holes + 1)
        clauses = pigeonhole(holes)
    elif kind in {"planted", "parity"}:
        rng = random.Random(spec["seed"])
        witness = [None] + [rng.randrange(2) for _ in range(variables)]
        available = range(1, variables + 1)
        if kind == "planted":
            while len(clauses) < spec["count"]:
                ids = rng.sample(available, 3)
                literals = [value if rng.randrange(2) else -value for value in ids]
                if any(witness[abs(literal)] == (literal > 0) for literal in literals):
                    clauses.append(literals)
        else:
            # Each pair of these three rows shares one variable. Their XOR has width six.
            core = rng.sample(available, 9)
            xor_ids = [tuple(sorted(core[index] for index in row))
                       for row in ((0, 1, 3, 4), (0, 2, 5, 6), (1, 2, 7, 8))]
            while len(xor_ids) < spec["count"]:
                ids = tuple(sorted(rng.sample(available, spec["width"])))
                if ids not in xor_ids:
                    xor_ids.append(ids)
            xors = [(list(ids), sum(witness[index] for index in ids) % 2) for ids in xor_ids]
            if spec["contradiction"]:
                support = sorted(set(xor_ids[0]) ^ set(xor_ids[1]) ^ set(xor_ids[2]))
                xors.append((support, 1 ^ xors[0][1] ^ xors[1][1] ^ xors[2][1]))
    else:
        raise ValueError(f"unsupported generator {kind}")
    cnf = clauses + [[index if value == 0 else -index for index, value in zip(ids, values)]
                     for ids, rhs in xors for values in product((0, 1), repeat=len(ids))
                     if sum(values) % 2 != rhs]
    return encode(variables, cnf), encode(variables, clauses, xors) if xors else None


def materialize(output):
    output.mkdir(parents=True, exist_ok=True)
    commit = capture(["git", "rev-parse", "HEAD"])
    rows = {"smoke": [], "smoke-native": [], "gauss": [], "gauss-native": []}
    smoke = json.loads((ROOT / "benchmarks/smoke.json").read_text())
    diagnostic = json.loads((ROOT / "benchmarks/gauss.json").read_text())
    for spec in [*smoke, diagnostic]:
        suite_name = "gauss" if spec is diagnostic else "smoke"
        instance = spec["id"]
        source = output / f"{instance}.source.json"
        source.write_text(json.dumps(spec, sort_keys=True, indent=2) + "\n", encoding="ascii")
        cnf, native = generate_case(spec)
        for suite, kind, contents in ((suite_name, "cnf", cnf), (suite_name + "-native", "xnf", native)):
            if contents is None:
                continue
            path = output / f"{instance}.{kind}"
            path.write_text(contents, encoding="ascii")
            rows[suite].append({
                "instance_id": instance, "sha256": sha256(path), "source_family": spec["family"],
                "format": kind, "path": path.name, "semantic_parameters": spec,
                "source_url": None, "split": suite_name,
                "encoding_commit": commit, "original_source_path": source.name,
                "original_source_sha256": sha256(source), "generator_commit": commit,
                "generator_sha256": sha256(Path(__file__)), "generator_seed": spec.get("seed"),
            })
    for suite, instances in rows.items():
        manifest = {
            "suite": suite, "exact_tweet_reproduction": False,
            "timing_regime": "identical_cnf_end_to_end" if not suite.endswith("-native") else "native_xor_file_end_to_end",
            "instances": instances,
        }
        path = output / f"{suite}.json"
        path.write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"{path} · {len(instances)} instances")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build/benchmarks")
    materialize(parser.parse_args().output)
