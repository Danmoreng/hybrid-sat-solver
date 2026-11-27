"""Generate fresh SHA cases with independently selected messages, bits and target digests."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil
import subprocess

from frobenius import ROOT, UPSTREAM, WORK, need, sha256
from validate.model import formula_rows

# k, seed, first/middle/last third of enumeration, partition
CASES = [
    (8, 662122, 0, "development"),
    (11, 662123, 1, "development"),
    (12, 662124, 2, "development"),
    (14, 662125, 2, "development"),
    (8, 918310, 2, "holdout"),
    (12, 918311, 0, "holdout"),
    (14, 918312, 1, "holdout"),
    (16, 918313, 2, "holdout"),
]
RYZEN_CASES = {
    "development": [
        (8, 776011, 0), (8, 776012, 2),
        (12, 776013, 0), (12, 776014, 2),
        (16, 776015, 1), (20, 776016, 2),
        (21, 776017, 0), (21, 776018, 1),
        (22, 776019, 0), (22, 776020, 2),
        (24, 776021, 1), (24, 776022, 2),
    ],
    "holdout": [
        (21, 9137601, 0), (21, 9137602, 2),
        (22, 9137603, 1), (23, 9137604, 2),
        (24, 9137605, 0), (24, 9137606, 1),
    ],
}


def byte_bit(pos):
    return 4 * (pos // 32) + 3 - (pos % 32) // 8, 1 << (pos % 8)


def instance(k, seed, third, split):
    rng = random.Random(seed)
    bits = sorted(rng.sample(range(64), k))
    suffix = rng.randbytes(24)
    while True:
        message = rng.randbytes(8) + suffix
        nonce = [bool(message[byte] & mask) for byte, mask in map(byte_bit, bits)]
        assignment = sum(value << index for index, value in enumerate(nonce))
        if 3 * assignment // (1 << k) == third:
            break
    fixed = bytearray(message)
    for byte, mask in map(byte_bit, bits):
        fixed[byte] &= ~mask
    return dict(id=f"{split[0]}{k:02d}", k=k, seed=seed, enumeration_third=third, split=split,
                bits=bits, fixed_message=fixed.hex(), digest=hashlib.sha256(message).hexdigest())


def permute_cnf(source, target, seed):
    with source.open(encoding="ascii") as input_file, target.open("w", encoding="ascii") as output:
        clauses = formula_rows(input_file)
        variables, count = next(clauses)
        ids = list(range(1, variables + 1))
        random.Random(seed).shuffle(ids)
        output.write(f"p cnf {variables} {count}\n")
        for _, clause in clauses:
            literals = (str(ids[lit - 1] if lit > 0 else -ids[-lit - 1]) for lit in clause)
            output.write(" ".join([*literals, "0"]) + "\n")
    return ids


def ryzen_representations(row, work, encoder):
    ident = row["id"]
    aig = work / (ident + ".aig")
    cnf = work / (ident + ".cnf")
    permuted = work / (ident + "-permuted.cnf")
    if encoder is not None:
        subprocess.run([encoder, "--aiger", "--copt=off", "--expect", "0=1",
                        "--compile-only", "--emit-cnf", cnf, aig],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    seed = row["seed"] + 1_000_000
    ids = permute_cnf(cnf, permuted, seed)
    forms = [(aig, "aig", {}), (cnf, "cnf", {"primary_variables": list(range(1, row["k"] + 1))}),
             (permuted, "permuted", {"primary_variables": ids[:row["k"]], "permutation_seed": seed})]
    return [dict(row, **metadata, id=f"{ident}-{form}", path=str(path.relative_to(ROOT)),
                 unpacked_sha256=sha256(path)) for path, form, metadata in forms]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rustc", default="rustc")
    cli.add_argument("--freeze", action="store_true")
    cli.add_argument("--ryzen", choices=RYZEN_CASES, help="generate a separate Ryzen partition")
    cli.add_argument("--cnf-layout", choices=("expanded", "direct"), default="expanded",
                     help="encode the exported AIG or write DIMACS from the pinned SHA generator")
    cli.add_argument("--cnf-encoder", type=Path, default=ROOT / "build/frobenius-final/hybrid-sat",
                     help="frozen AIG-to-CNF encoder for the Ryzen partitions")
    args = cli.parse_args()
    pinned = "96b57c7b7e3ed8261f5b647f6253edf97d0c2528"
    path = ROOT / "benchmarks/frobenius/fresh.json"
    source = "sha256-64r-nonce-scaling/src"
    work = WORK / "fresh"
    specs = CASES
    if args.ryzen:
        suite = "fresh" if args.cnf_layout == "expanded" else "fresh-direct"
        path = path.with_name(f"ryzen-{suite}-{args.ryzen}.json")
        work = ROOT / "results/ryzen7600" / suite / args.ryzen
        specs = [(*spec, args.ryzen) for spec in RYZEN_CASES[args.ryzen]]
    if args.freeze:
        need(not path.exists(), "fresh case manifest already frozen")
    work.mkdir(parents=True, exist_ok=True)
    for filename in ("aig.rs", "sha256.rs"):
        data = subprocess.check_output(["git", "-C", UPSTREAM, "show", f"{pinned}:{source}/{filename}"])
        (work / filename).write_bytes(data)
    shutil.copyfile(Path(__file__).with_suffix(".rs"), work / "main.rs")
    compiler = Path(shutil.which(args.rustc) or args.rustc).resolve()
    subprocess.run([compiler, "--edition=2021", "-O", work / "main.rs", "-o", work / "generate"], check=True)
    rows = []
    for spec in specs:
        row = instance(*spec)
        if args.ryzen:
            position = ("early", "middle", "late")[row["enumeration_third"]]
            row["id"] += "-" + position
        output = work / (row["id"] + ".aig")
        command = [work / "generate", row["fixed_message"], ",".join(map(str, row["bits"])), row["digest"], output]
        direct = args.ryzen and args.cnf_layout == "direct"
        if direct:
            command.append(output.with_suffix(".cnf"))
        subprocess.run(command, check=True)
        if args.ryzen:
            rows.extend(ryzen_representations(row, work, None if direct else args.cnf_encoder.resolve()))
        else:
            row["unpacked_sha256"] = sha256(output)
            rows.append(row)
    if args.freeze:
        path.write_text(json.dumps(rows, indent=2) + "\n")
    else:
        need(rows == json.loads(path.read_text()), "fresh case hashes differ from frozen manifest")


if __name__ == "__main__":
    main()
