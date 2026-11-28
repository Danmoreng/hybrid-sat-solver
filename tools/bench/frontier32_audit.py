"""Audit a full one-binary 300-second public SHA ladder in both original formats."""
import argparse
import csv
import json
from pathlib import Path
import shlex
from statistics import median

from frobenius import MANIFEST


def audit(path, binary_sha256, cpu, profiles):
    manifest = json.loads(MANIFEST.read_text())
    hashes = {row["path"]: row["unpacked_sha256"] for row in manifest["inputs"]}
    with path.open(newline="") as source:
        rows = list(csv.DictReader(source))
    formats = {"cnf": "cnf-converted", "aig": "aig-orig"}
    widths = [f"k{width:02}" for width in range(1, 33)]
    by_case = {(row["track"], row["case"]): row for row in rows}
    if len(by_case) != len(rows) or not set(by_case) <= {(track, case) for track in formats for case in widths}:
        raise SystemExit("Unexpected or duplicate input in the public ladder")
    binaries = {row["binary_sha256"] for row in rows}
    if len(binaries) != 1 or (binary_sha256 is not None and binaries != {binary_sha256}):
        raise SystemExit("Expected one frozen executable for both formats")
    complete = True
    for track, directory in formats.items():
        selected = [row for row in rows if row["track"] == track]
        if selected and len({row["flags"] for row in selected}) != 1:
            raise SystemExit(f"{track}: expected one frozen set of flags")
        if selected and profiles and shlex.split(selected[0]["flags"]) != profiles[track]:
            raise SystemExit(f"{track}: options differ from the declared freeze")
        verified = []
        missing = []
        for case in widths:
            row = by_case.get((track, case))
            if row is None:
                missing.append(f"{case}:missing")
                continue
            name = f"sha256-64r-nonce-scaling/{directory}/sha256_64r_{case}.{track}.xz"
            if (row["input_sha256"], row["cpu"], float(row["timeout_s"]), row["trial"], row["variant"]) != (
                    hashes[name], str(cpu), 300.0, "0", "candidate"):
                raise SystemExit(f"{track} {case}: trial identity differs from the frozen protocol")
            details = json.loads(row["details"])
            if (row["event"] == "SOLVED" and row["verified"] == "True" and row["status"] == "SAT"
                    and details.get("digest") == "VERIFIED" and 0 < float(row["solver_s"]) <= 300
                    and float(row["checker_s"]) > 0):
                verified.append(row)
            else:
                missing.append(f"{case}:{row['event']}")
        complete &= not missing
        par2 = sum(float(row["solver_s"]) for row in verified) + 600 * len(missing)
        print(f"{track}: {len(verified)}/32 verified, PAR-2 sum {par2:.3f} s")
        if verified:
            medians = " ".join(f"{key}={median(float(row[key]) for row in verified):.4f}"
                               for key in ("solver_s", "checker_s", "total_s", "rss_kib"))
            print(f"  Medians over verified cases: {medians}")
        if missing:
            print(f"  Unverified: {', '.join(missing)}")
    return 0 if complete else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", type=Path, help="the full-detail exporter output")
    parser.add_argument("--binary-sha256", help="the hash pinned before scoring")
    parser.add_argument("--cpu", type=int, default=5)
    parser.add_argument("--freeze", type=Path, help="expected executable, CPU and profile options")
    args = parser.parse_args()
    profiles = None
    if args.freeze:
        freeze = json.loads(args.freeze.read_text())
        if args.binary_sha256 and args.binary_sha256 != freeze["binary_sha256"]:
            parser.error("the supplied hash differs from the freeze")
        args.binary_sha256 = freeze["binary_sha256"]
        args.cpu = freeze["cpu"]
        profiles = freeze["profiles"]
    return audit(args.trials, args.binary_sha256, args.cpu, profiles)


if __name__ == "__main__":
    raise SystemExit(main())
