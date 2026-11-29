"""Materialize fixed CNF/native cases for exact component-cache normalization."""
import argparse
import json
from pathlib import Path
import random

from generate import cached_parts, component_case, encode, planted_clauses
from run import ROOT, need, sha256
from search_reduction import dump


def prepare(design, target):
    target.mkdir(parents=True, exist_ok=True)
    historical = {case["id"]: case for case in json.loads((ROOT / "benchmarks/component-cache.json").read_text())}
    instances = {False: [], True: []}
    revision = "e84d8cd"
    for spec in [historical[key] for key in design["historical_controls"]] + design["confirmation"]:
        native = spec.get("native", False)
        fresh = "transform" in spec
        if spec["kind"] == "planted":
            rng = random.Random(spec["seed"])
            variables = spec["variables"]
            available = range(1, variables + 1)
            clauses = planted_clauses(rng, available, {var: bool(rng.getrandbits(1)) for var in available}, spec["count"])
            xors = []
        elif spec["kind"] == "cached-parts":
            variables, clauses, xors = cached_parts(spec)
        else:
            variables, clauses, xors = component_case(spec)
        if fresh:
            rng = random.Random(spec["seed"] + 1_000_000)
            for row in clauses:
                rng.shuffle(row)
            rng.shuffle(clauses)
            if spec["transform"] == "unit-bridge":
                guard = variables + 1
                bridges = [[guard, first, first + 1] for first in range(1, variables + 1, 12)]
                clauses = [[guard], *bridges, *clauses]
                variables += 1
            if spec["transform"] == "signed-xor":
                rewritten = []
                for scope, rhs in xors:
                    left = -scope[0]
                    repeated = rng.choice(scope)
                    row = [left, *scope[1:], repeated, -repeated]
                    rng.shuffle(row)
                    # The negated first literal and opposite-sign duplicate each flip parity.
                    # Keep the resulting signed row in exactly its shuffled order.
                    rewritten.append((row, rhs))
                xors = rewritten
                rng.shuffle(xors)
        name = spec["id"]
        suffix = "xnf" if native else "cnf"
        data = encode(variables, clauses, xors if native else ())
        path = target / f"{name}.{suffix}"
        if path.exists():
            need(path.read_text() == data, f"frozen input changed: {name}")
        else:
            path.write_text(data)
        original = target / f"{name}.source.json"
        parameters = dict(spec, variables=variables)
        if original.exists():
            need(json.loads(original.read_text()) == parameters, f"source metadata changed: {name}")
        else:
            dump(original, parameters)
        instances[native].append(dict(instance_id=name, path=path.name, sha256=sha256(path),
                                      source_family=spec["family"], format=suffix, semantic_parameters=parameters,
                                      split="confirmation" if fresh else "regression", encoding_commit=revision,
                                      original_source_path=original.name, original_source_sha256=sha256(original),
                                      expected_status=spec["expected_status"]))
    for native, inputs in instances.items():
        suite = "component-cache-native" if native else "component-cache"
        lock = target / (suite + ".json")
        data = dict(suite=suite, timing_regime="native_xor_file_end_to_end" if native else "identical_cnf_end_to_end",
                    exact_tweet_reproduction=False, instances=inputs)
        if lock.exists():
            need(json.loads(lock.read_text()) == data, f"manifest changed: {suite}")
        else:
            dump(lock, data)
    print(f"Frozen {sum(map(len, instances.values()))} cache instances")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(json.loads(args.design.read_text()), args.output)
