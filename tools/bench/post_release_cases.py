"""Materialize the predeclared post-release development and holdout inputs."""
import argparse
import json
from pathlib import Path
import random
import subprocess

from circuit_cases import Aag
from frobenius import ROOT, UPSTREAM, need, sha256
from frobenius_fresh import instance, permute_cnf
from validate.model import formula_rows

OUT = ROOT / "results/post-release/inputs"
MANIFESTS = ROOT / "benchmarks/post-release"
PIN = "96b57c7b7e3ed8261f5b647f6253edf97d0c2528"
SHA = {
    "development": [
        (8, 764301, 1), (12, 764302, 0), (16, 764303, 2),
        (18, 764304, 1), (20, 764305, 2), (21, 764306, 0),
        (21, 764307, 1), (21, 764308, 2), (24, 764309, 1),
        (26, 764310, 0), (27, 764311, 0), (27, 764312, 1),
        (27, 764313, 2), (28, 764314, 0), (30, 764315, 1), (32, 764316, 2),
    ],
    "holdout": [
        (9, 935801, 2), (12, 935802, 1), (17, 935803, 0), (19, 935804, 1),
        (22, 935805, 0), (25, 935806, 2), (27, 935807, 1),
    ],
}
CIRCUITS = {
    "development": [
        ("adder-mux-12-short", 12, 1, 764331),
        ("adder-mux-12-long", 12, 512, 764332),
        ("adder-mux-18-short", 18, 3, 764333),
        ("adder-mux-18-long", 18, 512, 764334),
    ],
    "holdout": [
        ("adder-mux-14-holdout", 14, 11, 935831),
        ("adder-mux-19-holdout", 19, 384, 935832),
    ],
}


def entry(path, **metadata):
    return dict(metadata, path=path.relative_to(ROOT).as_posix(), unpacked_sha256=sha256(path))


def shuffle_cnf(source, target, seed):
    with source.open() as input_file:
        clauses = formula_rows(input_file)
        variables, count = next(clauses)
        rows = [clause for _, clause in clauses]
    random.Random(seed).shuffle(rows)
    with target.open("w") as output:
        output.write(f"p cnf {variables} {count}\n")
        for clause in rows:
            output.write(" ".join(map(str, clause)) + " 0\n")


def build_generator(rustc):
    directory = OUT / "generator"
    directory.mkdir(parents=True, exist_ok=True)
    for name in ("aig.rs", "sha256.rs"):
        upstream = f"{PIN}:sha256-64r-nonce-scaling/src/{name}"
        (directory / name).write_bytes(subprocess.check_output(["git", "-C", UPSTREAM, "show", upstream]))
    (directory / "main.rs").write_bytes(Path(__file__).with_name("frobenius_fresh.rs").read_bytes())
    generator = directory / "generate"
    subprocess.run([rustc, "--edition=2021", "-O", directory / "main.rs", "-o", generator], check=True)
    return generator


def sha_cases(split, generator):
    out = OUT / split
    rows = []
    for width, seed, third in SHA[split]:
        data = instance(width, seed, third, split)
        task = f"{data['id']}-{('early', 'middle', 'late')[third]}-{seed}"
        data.update(id=task, task=task, family="sha256", expected="SAT")
        aig, cnf = (out / f"{task}.{extension}" for extension in ("aig", "cnf"))
        subprocess.run([generator, data["fixed_message"], ",".join(map(str, data["bits"])),
                        data["digest"], aig, cnf], check=True)
        rows.extend([entry(aig, **dict(data, id=task + "-aig", format="aig")),
                     entry(cnf, **dict(data, id=task + "-cnf", format="cnf",
                                       primary_variables=list(range(1, width + 1))))])
        if width in {8, 12, 16, 21, 22}:
            shuffled, renamed = (out / f"{task}-{name}.cnf" for name in ("shuffled", "renamed"))
            shuffle_cnf(cnf, shuffled, seed + 10_000)
            mapping = permute_cnf(cnf, renamed, seed + 20_000)
            rows.extend([
                entry(shuffled, **dict(data, id=task + "-shuffled", format="cnf",
                                       primary_variables=list(range(1, width + 1)), transform_seed=seed + 10_000)),
                entry(renamed, **dict(data, id=task + "-renamed", format="cnf", primary_variables=mapping[:width],
                                      transform_seed=seed + 20_000)),
            ])
    return rows


def circuit_cases(split, encoder):
    out = OUT / split
    rows = []
    for task, width, depth, seed in CIRCUITS[split]:
        rng = random.Random(seed)
        network = Aag(width)
        pins = list(range(2, 2 * width + 1, 2))
        values = [0] + [rng.randrange(2) for _ in pins]
        carry = 0
        for _ in range(depth):
            next_pins = []
            for index, a in enumerate(pins):
                b = pins[(index + 1) % width]
                prop = network.xor(a, b)
                total = network.xor(prop, carry)
                carry = network.disjunction(network.conjunction(a, b), network.conjunction(prop, carry))
                control = pins[(index + 3) % width] ^ rng.randrange(2)
                next_pins.append(network.mux(control, total, a ^ 1))
            pins = next_pins
        for a, b in network.definitions:
            values.append((values[a // 2] ^ (a & 1)) & (values[b // 2] ^ (b & 1)))
        payload = 1
        for pin in pins:
            payload = network.conjunction(payload, 2 * (pin // 2) + (values[pin // 2] ^ 1))
        aag, aig, cnf = (out / f"{task}.{extension}" for extension in ("aag", "aig", "cnf"))
        network.write(aag, [payload])
        command = [encoder, "--aiger", "--copt=off", "--expect", "0=1", "--compile-only"]
        subprocess.run([*command, "--emit-aig", aig, "--emit-cnf", cnf, aag], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        meta = dict(task=task, seed=seed, split=split, family="adder-mux", primary_inputs=width, expected="SAT")
        rows.extend([entry(path, **dict(meta, id=f"{task}-{suffix}", format=suffix))
                     for suffix, path in (("aag", aag), ("aig", aig), ("cnf", cnf))])
        if depth <= 11:
            unsat_aag, unsat_cnf = (out / f"{task}-unsat.{extension}" for extension in ("aag", "cnf"))
            network.write(unsat_aag, [network.conjunction(payload, payload ^ 1)])
            subprocess.run([*command, "--emit-cnf", unsat_cnf, unsat_aag], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            rows.append(entry(unsat_cnf, **dict(meta, id=task + "-unsat", format="cnf", expected="UNSAT",
                                               source_path=unsat_aag.relative_to(ROOT).as_posix(),
                                               source_sha256=sha256(unsat_aag))))
    return rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rustc", type=Path, required=True)
    cli.add_argument("--encoder", type=Path, default=ROOT / "build/post-release-reference/hybrid-sat")
    cli.add_argument("--freeze", action="store_true")
    args = cli.parse_args()
    generator = build_generator(args.rustc.resolve())
    MANIFESTS.mkdir(parents=True, exist_ok=True)
    for split in SHA:
        manifest = MANIFESTS / f"{split}.json"
        if args.freeze:
            need(not manifest.exists(), f"manifest already frozen: {manifest}")
        (OUT / split).mkdir(parents=True, exist_ok=True)
        rows = sha_cases(split, generator) + circuit_cases(split, args.encoder.resolve())
        if args.freeze:
            manifest.write_text(json.dumps(rows, indent=2) + "\n")
        else:
            need(rows == json.loads(manifest.read_text()), f"inputs differ from {manifest}")
        print(split, len(rows), sha256(manifest))


if __name__ == "__main__":
    main()
