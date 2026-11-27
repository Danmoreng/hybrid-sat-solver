"""Generate fresh SHA cases with independently selected messages, bits and target digests."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil
import subprocess

from frobenius import ROOT, UPSTREAM, WORK, need, sha256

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


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rustc", default="rustc")
    cli.add_argument("--freeze", action="store_true")
    args = cli.parse_args()
    pinned = "96b57c7b7e3ed8261f5b647f6253edf97d0c2528"
    path = ROOT / "benchmarks/frobenius/fresh.json"
    source = "sha256-64r-nonce-scaling/src"
    work = WORK / "fresh"
    work.mkdir(parents=True, exist_ok=True)
    for filename in ("aig.rs", "sha256.rs"):
        data = subprocess.check_output(["git", "-C", UPSTREAM, "show", f"{pinned}:{source}/{filename}"])
        (work / filename).write_bytes(data)
    shutil.copyfile(Path(__file__).with_suffix(".rs"), work / "main.rs")
    compiler = Path(shutil.which(args.rustc) or args.rustc).resolve()
    subprocess.run([compiler, "--edition=2021", "-O", work / "main.rs", "-o", work / "generate"], check=True)
    rows = []
    for spec in CASES:
        row = instance(*spec)
        output = work / (row["id"] + ".aig")
        subprocess.run([work / "generate", row["fixed_message"], ",".join(map(str, row["bits"])),
                        row["digest"], output], check=True)
        row["unpacked_sha256"] = sha256(output)
        rows.append(row)
    if args.freeze:
        need(not path.exists(), "fresh case manifest already frozen")
        path.write_text(json.dumps(rows, indent=2) + "\n")
    else:
        need(rows == json.loads(path.read_text()), "fresh case hashes differ from frozen manifest")


if __name__ == "__main__":
    main()
