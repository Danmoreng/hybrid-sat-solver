"""Materialize the fixed clause-order and variable-order controls for M26."""
import argparse
import json
import random
from pathlib import Path
from types import SimpleNamespace

from circuit_cases import Aag
from frobenius import MANIFEST, ROOT, WORK, cases, need, sha256

CONTROL = ROOT / "benchmarks/frobenius/m26-controls.json"


def materialize():
    base = cases(json.loads(MANIFEST.read_text()), SimpleNamespace(track="cnf", cases=["12"], cases_file=None))[0]
    source = Path(base["path"])
    need(sha256(source) == base["unpacked_sha256"], "prepare the pinned SHA inputs first")
    directory = WORK / "controls"
    directory.mkdir(parents=True, exist_ok=True)
    result = []
    for name, seed, permuted in (("k12-shuffled", 513802, False), ("k12-permuted", 513803, True)):
        rng = random.Random(seed)
        header, *lines = source.read_text().splitlines()
        _, _, n, _ = header.split()
        variables = list(range(1, int(n) + 1))
        if permuted:
            rng.shuffle(variables)
        rng.shuffle(lines)
        path = directory / (name + ".cnf")
        with path.open("w") as output:
            output.write(header + "\n")
            for line in lines:
                literals = list(map(int, line.split()))[:-1]
                rng.shuffle(literals)
                output.write(" ".join(str(variables[abs(lit) - 1] if lit > 0 else -variables[-lit - 1])
                                      for lit in literals) + " 0\n")
        row = dict(base, id=name, seed=seed, primary_variables=variables[:12], unpacked_sha256=sha256(path))
        row["path"] = str(path.relative_to(ROOT))
        result.append(row)
    return result


def materialize_words():
    directory = WORK / "controls"
    directory.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, seed in (("word-rotation", 442801), ("word-permutation", 442802),
                       ("word-addition", 442803), ("word-carry-mutant", 442804)):
        rng = random.Random(seed)
        net = Aag(64)
        left = list(range(2, 65, 2))
        right = list(range(66, 129, 2))
        if name == "word-rotation":
            right = right[5:] + right[:5]
        if name == "word-permutation":
            right[2], right[27] = right[27] ^ 1, right[2]
        outputs = []
        carry = 0
        for bit, (a, b) in enumerate(zip(left, right, strict=True)):
            propagate = net.xor(a, b)
            if "word-addition" == name or "word-carry-mutant" == name:
                outputs.append(net.xor(propagate, carry) if bit else propagate)
                direct = net.conjunction(a, b)
                carry = net.disjunction(direct, net.conjunction(propagate, carry)) if bit else direct
                if name == "word-carry-mutant" and bit == 15:
                    carry ^= 1
            else:
                outputs.append(propagate)
        if carry:
            outputs.append(carry)
        trial = [rng.randrange(2) for _ in range(net.inputs)]
        free = rng.sample(range(1, 65), 13)
        assumptions = [idx if value else -idx for idx, value in enumerate(trial, 1) if idx not in free]
        values = [0, *trial]
        for a, b in net.definitions:
            values.append((values[a // 2] ^ (a & 1)) & (values[b // 2] ^ (b & 1)))
        root = 1
        for pin in outputs:
            root = net.conjunction(root, 2 * (pin // 2) + (values[pin // 2] ^ 1))
        path = directory / (name + ".aig")
        net.write(path, [root])
        rows.append(dict(id=name, path=str(path.relative_to(ROOT)), primary_inputs=64, assumptions=assumptions,
                         seed=seed, unpacked_sha256=sha256(path)))
    return rows


def materialize_miter():
    directory = WORK / "controls"
    directory.mkdir(parents=True, exist_ok=True)
    pinned = json.loads(MANIFEST.read_text())
    source = WORK / "inputs/cec_mult_6x6_arr_vs_wal.cnf"
    entry, = [row for row in pinned["inputs"] if row.get("instance") == source.stem]
    need(sha256(source) == entry["unpacked_sha256"], "prepare the pinned multiplier first")
    header, *rows = source.read_text().splitlines()
    variables = int(header.split()[2])
    roots = [int(line.split()[0]) for line in rows if len(line.split()) == 2]
    mismatch, = roots
    rows = [row for row in rows if len(row.split()) != 2]
    x, y = 17, 23
    encoded = x | (y << 6)
    assignments = [i + 1 if (encoded >> i) & 1 else -i - 1 for i in range(12)]
    def conjunction(a, b):
        nonlocal variables
        variables += 1
        rows.extend([f"{-variables} {a} 0", f"{-variables} {b} 0", f"{variables} {-a} {-b} 0"])
        return variables
    trigger = assignments[0]
    for literal in assignments[1:]:
        trigger = conjunction(trigger, literal)
    rows.append(f"{-conjunction(-mismatch, -trigger)} 0")
    path = directory / "multiplier-one-counterexample.cnf"
    path.write_text(f"p cnf {variables} {len(rows)}\n" + "\n".join(rows) + "\n")
    return [dict(id=path.stem, path=str(path.relative_to(ROOT)), expected="SAT", mismatching_operands=[x, y],
                 unpacked_sha256=sha256(path))]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--freeze", action="store_true")
    suite = cli.add_mutually_exclusive_group()
    suite.add_argument("--word", action="store_true")
    suite.add_argument("--miter", action="store_true")
    args = cli.parse_args()
    if args.word:
        rows, manifest = materialize_words(), CONTROL.with_name("m27-controls.json")
    elif args.miter:
        rows, manifest = materialize_miter(), CONTROL.with_name("m31-controls.json")
    else:
        rows, manifest = materialize(), CONTROL
    if args.freeze:
        need(not manifest.exists(), "control manifest already frozen")
        manifest.write_text(json.dumps(rows, indent=2) + "\n")
    else:
        need(rows == json.loads(manifest.read_text()), "control inputs differ from frozen manifest")


if __name__ == "__main__":
    main()
