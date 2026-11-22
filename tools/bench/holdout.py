"""Materialize the frozen 30-case analogue and official SAT Competition sample."""
import argparse
from hashlib import sha256 as digest
from itertools import product
import json
import lzma
from pathlib import Path
import random
import shutil
import subprocess
import sys
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.append(str(Path(__file__).resolve().parents[1] / "validate"))
from build_deps import DEPS, ROOT, capture, sha256
from circuit_cases import adder, duplicate_query, ordered_associativity
from circuit_run import flags
from generate import encode, generate_case
from holdout_circuits import multiplier, mux_miter, reduced_hash, reference_self_check

CIRCUITS = {"adder": adder, "duplicate": duplicate_query, "associativity": ordered_associativity,
            "multiplier": multiplier, "mux-miter": mux_miter, "hash": reduced_hash}


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def manifest(destination, suite, instances, native=False):
    write_json(destination / f"{suite}.json", {
        "suite": suite, "exact_tweet_reproduction": False, "instances": instances,
        "timing_regime": "native_xor_file_end_to_end" if native else "identical_cnf_end_to_end",
    })


def row(destination, name, family, cnf, source, parameters, commit, *, native=False, pins=None):
    return {
        "instance_id": name, "source_family": family, "path": cnf.relative_to(destination).as_posix(),
        "format": "xnf" if native else "cnf", "sha256": sha256(cnf), "semantic_parameters": parameters,
        "split": "frozen_holdout", "encoding_commit": commit,
        "original_source_path": source.relative_to(destination).as_posix(), "original_source_sha256": sha256(source),
        **(pins or {}),
    }


def affine(spec):
    rng = random.Random(spec["seed"])
    count, variables, width = (spec[k] for k in ("rank", "variables", "width"))
    witness = [None] + [rng.randrange(2) for _ in range(variables)]
    free = list(range(count + 1, variables + 1))
    xors = []
    for pivot in range(1, count + 1):
        support = [pivot, *sorted(rng.sample(free, width - 1))]
        xors.append((support, sum(witness[var] for var in support) % 2))
    if not spec["sat"]:
        a, b = xors[:2]
        xors.append((sorted(set(a[0]) ^ set(b[0])), 1 ^ a[1] ^ b[1]))
    return variables, xors


def noncircuit(spec):
    if spec["kind"] == "affine-rank":
        variables, xors = affine(spec)
        cnf = [[var if not b else -var for var, b in zip(support, bits, strict=True)]
               for support, parity in xors for bits in product((0, 1), repeat=len(support)) if sum(bits) % 2 != parity]
        return encode(variables, cnf), encode(variables, (), xors)
    if spec["kind"] == "cycle-color":
        vertices, colors = spec["vertices"], spec["colors"]
        var = lambda vertex, color: vertex * colors + color + 1
        clauses = [[var(vertex, color) for color in range(colors)] for vertex in range(vertices)]
        clauses += [[-var(vertex, a), -var(vertex, b)]
                    for vertex in range(vertices) for a in range(colors) for b in range(a + 1, colors)]
        clauses += [[-var(vertex, color), -var((vertex + 1) % vertices, color)]
                    for vertex in range(vertices) for color in range(colors)]
        return encode(vertices * colors, clauses), None
    if spec["kind"] == "random-k":
        rng = random.Random(spec["seed"])
        variables = spec["variables"]
        clauses = [[rng.choice((-1, 1)) * x for x in rng.sample(range(1, variables + 1), spec["width"])]
                   for _ in range(spec["count"])]
        return encode(variables, clauses), None
    return generate_case(spec)


def materialize_analogue(destination, candidate, commit):
    destination.mkdir(parents=True)
    specs = json.loads((ROOT / "benchmarks/analogue30.json").read_text())
    reference_self_check()
    cnf_instances, xor_instances, circuits = [], [], []
    for original in specs:
        spec = dict(original)
        name, family = spec["id"], spec["family"]
        directory = destination / name
        directory.mkdir()
        cnf = directory / "query.cnf"
        source = directory / "source.json"
        source_hashes = {}
        if spec["kind"] == "circuit":
            result = CIRCUITS[spec["generator"]](directory, **spec["parameters"])
            if isinstance(result, tuple):
                query, details = result
                spec["reference"] = details
            else:
                query = result
            spec["query"] = query
            source_hashes = {file.name: sha256(file) for file in sorted(directory.glob("*.aag"))}
            subprocess.run([candidate, "--aiger", "--copt=off", "--compile-only", "--emit-cnf", cnf,
                            *flags(query, directory), directory / "left.aag"],
                           check=True, capture_output=True, timeout=30)
        else:
            cnf_bytes, native_bytes = noncircuit(spec)
            cnf.write_text(cnf_bytes, encoding="ascii")
            if native_bytes is not None:
                native = directory / "query.xnf"
                native.write_text(native_bytes, encoding="ascii")
        write_json(source, {**spec, "source_files": source_hashes})
        pins = {"generator_seed": spec.get("seed", spec.get("parameters", {}).get("seed")),
                "source_url": None, "generator_sha256": sha256(Path(__file__))}
        cnf_instances.append(row(destination, name, family, cnf, source, spec, commit, pins=pins))
        if source_hashes:
            circuits.append({"id": name, "family": family, "parameters": spec, "query": spec["query"],
                             "directory": name, "source_files": source_hashes})
        native = directory / "query.xnf"
        if native.is_file():
            xor_instances.append(row(destination, name, family, native, source, spec, commit,
                                     native=True, pins=pins))
    manifest(destination, "analogue30", cnf_instances)
    manifest(destination, "analogue30-native", xor_instances, native=True)
    write_json(destination / "circuit-holdout.json", {"schema": 1, "cases": circuits})


def download(url, target, expected_hash, limit):
    if target.is_file():
        if sha256(target) != expected_hash:
            raise ValueError(f"stale archive hash for {target}")
        return
    temporary = target.with_suffix(".part")
    try:
        checksum = digest()
        size = 0
        with urlopen(url, timeout=60) as response, temporary.open("wb") as sink:
            for block in iter(lambda: response.read(1024 * 1024), b""):
                size += len(block)
                if size > limit:
                    raise ValueError(f"download exceeds pinned size limit for {url}")
                checksum.update(block)
                sink.write(block)
        if checksum.hexdigest() != expected_hash:
            raise ValueError(f"download hash mismatch for {url}")
        temporary.replace(target)
    finally:
        if temporary.exists():
            temporary.unlink()


def materialize_official(destination, cache, commit):
    metadata = json.loads((ROOT / "benchmarks/sat2026.json").read_text())
    cache.mkdir(parents=True, exist_ok=True)
    uri_list = cache / "track_main_2026.uri"
    download(metadata["uri_list"], uri_list, metadata["uri_list_sha256"], 1024 * 1024)
    lines = [line.strip() for line in uri_list.read_text().splitlines() if line.strip()]
    chosen = metadata["sample"]
    if len(lines) != metadata["source_count"]:
        raise ValueError("unexpected number of official cases")
    destination.mkdir(parents=True)
    shutil.copyfile(uri_list, destination / uri_list.name)
    rows = []
    for index, case in enumerate(chosen):
        position = (2 * index + 1) * len(lines) // (2 * len(chosen))
        url = lines[position].replace("http:", "https:", 1)
        if case["position"] != position + 1 or case["url"] != url or not url.endswith("/" + case["key"]):
            raise ValueError("official lock does not match the sampling rule")
        archive = cache / (case["key"] + ".download")
        download(url, archive, case["sha256"], case["bytes"])
        identifier = f"sat2026-{case['position']:03d}-{case['key'][:8]}"
        cnf = destination / (identifier + ".cnf")
        hash_cnf = digest()
        size = 0
        with lzma.open(archive, "rb") as infile, cnf.open("wb") as out:
            for block in iter(lambda: infile.read(1024 * 1024), b""):
                size += len(block)
                if size > case["cnf_bytes"]:
                    raise ValueError(f"decompressed input exceeds pinned size for {identifier}")
                hash_cnf.update(block)
                out.write(block)
        if size != case["cnf_bytes"] or hash_cnf.hexdigest() != case["cnf_sha256"]:
            raise ValueError(f"decompressed input hash mismatch for {identifier}")
        source = destination / (identifier + ".source.json")
        spec = {**case, "official_uri_list_sha256": metadata["uri_list_sha256"]}
        write_json(source, spec)
        rows.append(row(destination, identifier, "sat2026-main", cnf, source, spec, commit,
                        pins={"source_url": url}))
    manifest(destination, "sat2026", rows)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("suite", choices=("analogue", "official"))
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--candidate", type=Path, default=ROOT / "build/release/hybrid-sat")
    cli.add_argument("--official-cache", type=Path, default=DEPS / "sat2026")
    args = cli.parse_args()
    commit = capture(["git", "rev-parse", "HEAD"])
    if args.suite == "analogue":
        materialize_analogue(args.output.resolve(), args.candidate.resolve(), commit)
    else:
        materialize_official(args.output.resolve(), args.official_cache.resolve(), commit)


if __name__ == "__main__":
    main()
