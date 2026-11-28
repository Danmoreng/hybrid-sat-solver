"""Regenerate the locked SHA ladder inputs and multi-witness controls."""
import argparse
from hashlib import sha256 as hashlib_sha256
import json
from pathlib import Path
from random import Random
import subprocess

from circuit_cases import Aag
from frobenius import ROOT, need, sha256
from frobenius_fresh import byte_bit, instance, permute_cnf

LOCK = ROOT / "benchmarks/astra-search-order"


def source_nonce(width, seed):
    rng = Random(seed)
    pins = rng.sample(range(64), 32)
    message = rng.randbytes(32)
    bits = sorted(pins[:width])
    fixed = bytearray(message)
    for byte, mask in map(byte_bit, bits):
        fixed[byte] &= ~mask
    return dict(k=width, seed=seed, bits=bits, fixed_message=fixed.hex(),
                digest=hashlib_sha256(message).hexdigest())


def case_record(case, path, tag, track, **extra):
    return dict(case, **extra, id=tag, track=track, path=str(path), unpacked_sha256=sha256(path))


def generate(generator, inputs, case, stem, *, cnf=True):
    aig = inputs / (stem + ".aig")
    dimacs = aig.with_suffix(".cnf")
    command = [generator, case["fixed_message"], ",".join(map(str, case["bits"])), case["digest"], aig]
    if cnf:
        command.append(dimacs)
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    rows = [case_record(case, aig, stem, "aig")]
    if cnf:
        rows.append(case_record(case, dimacs, stem, "cnf", primary_variables=list(range(1, case["k"] + 1))))
        renamed = inputs / (stem + "-renamed.cnf")
        permutation_seed = case["seed"] + 1_000_000 + case["k"]
        mapping = permute_cnf(dimacs, renamed, permutation_seed)
        rows.append(case_record(case, renamed, stem + "-renamed", "cnf", primary_variables=mapping[:case["k"]],
                                permutation_seed=permutation_seed))
    return rows


def multi_witness(inputs, width, seed):
    rng = Random(seed + width)
    accepted = sorted(rng.sample(range(1 << width), 4))
    net = Aag(width)
    terms = []
    for value in accepted:
        term = 1
        for pin in range(width):
            term = net.conjunction(term, 2 * (pin + 1) + int(not (value >> pin & 1)))
        terms.append(term)
    output = 0
    for term in terms:
        output = net.disjunction(output, term)
    identity = f"multi-{width}"
    circuit = inputs / (identity + ".aag")
    net.write(circuit, [output])
    return case_record(dict(k=width, seed=seed, family=f"multi-{seed}", accepted=accepted), circuit, identity, "aig")


def save(manifest, cases):
    locked = json.loads((LOCK / manifest.name).read_text())
    expected = [{**row, "path": Path(row["path"]).name} for row in locked]
    generated = [{**row, "path": Path(row["path"]).name} for row in cases]
    need(generated == expected, f"generated metadata or input hashes differ from {LOCK / manifest.name}")
    manifest.write_text(json.dumps(cases, indent=2) + "\n")
    print(manifest.name, len(cases))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--generator", type=Path, default=ROOT / "results/post-release/inputs/generator/generate")
    args = cli.parse_args()
    design = json.loads((LOCK / "freeze.json").read_text())["study_design"]
    output = args.output.resolve()
    inputs = output / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    generator = args.generator.resolve()
    order_cases = []
    for seed in design["order_seeds"]:
        for width in design["order_widths"]:
            case = dict(source_nonce(width, seed), family=f"sha-{seed}")
            order_cases.extend(generate(generator, inputs, case, f"order-{seed}-{width}"))
    order_cases.extend(multi_witness(inputs, width, design["multi_witness_seed"])
                       for width in design["multi_witness_widths"])
    save(output / "fresh-order.json", order_cases)
    crossover_cases = []
    for width in design["crossover_widths"]:
        for third in design["crossover_thirds"]:
            seed = design["crossover_seed_base"] + width * 10 + third
            identity = f"crossover-{width}-{third}"
            case = dict(instance(width, seed, third, "holdout"), family=f"sha-{seed}")
            crossover_cases.extend(generate(generator, inputs, case, identity, cnf=False))
    save(output / "fresh-crossover.json", crossover_cases)


if __name__ == "__main__":
    main()
