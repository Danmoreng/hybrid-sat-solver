"""Render verified Frobenius timings and paired comparisons from a trial export."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median


def formatted(seconds):
    return f"{seconds:.6f}" if seconds is not None else "–"


def seconds(row, field):
    return float(row[field]) if row[field] else None


def result_text(row):
    if row["event"] == "SOLVED":
        return " / ".join(formatted(seconds(row, key)) for key in ("solver_s", "checker_s", "total_s"))
    if row["event"] == "TIMEOUT":
        return f">{float(row['timeout_s']):g}"
    if row["event"] == "FILE_LIMIT":
        return "proof-size limit"
    return "skipped"


def report(rows, candidate, comparisons):
    runs = defaultdict(list)
    for row in rows:
        if row["event"] not in {"SOLVED", "TIMEOUT", "SKIPPED", "FILE_LIMIT"}:
            raise ValueError(f"unexpected event in {row}")
        if row["event"] == "SOLVED" and row["verified"] != "True":
            raise ValueError(f"unverified solution in {row}")
        runs[row["run"]].append(row)

    for run, trials in runs.items():
        variants = list(dict.fromkeys(row["variant"] for row in trials))
        keys = sorted({(row["case"], int(row["trial"])) for row in trials})
        indexed = {(row["case"], int(row["trial"]), row["variant"]): row for row in trials}
        if len(indexed) != len(trials):
            raise ValueError(f"duplicate trial in {run}")
        print(f"### {run}\n")
        print("| Profile | Verified | Timeouts | File limits | Skipped | Recorded-trial PAR-2, s |")
        print("|---|---:|---:|---:|---:|---:|")
        for variant in variants:
            present = [row for row in trials if row["variant"] == variant]
            solved = [row for row in present if row["event"] == "SOLVED"]
            timeout = sum(row["event"] == "TIMEOUT" for row in present)
            capped = sum(row["event"] == "FILE_LIMIT" for row in present)
            skipped = sum(row["event"] == "SKIPPED" for row in present)
            par2 = sum(float(row["solver_s"]) if row["event"] == "SOLVED" else 2 * float(row["timeout_s"])
                       for row in present)
            print(f"| {variant} | {len(solved)}/{len(present)} | {timeout} | {capped} | {skipped} | {par2:.3f} |")
        print()

        for reference in comparisons:
            pairs = []
            for case, trial in keys:
                left = indexed.get((case, trial, candidate))
                right = indexed.get((case, trial, reference))
                if left and right and left["event"] == right["event"] == "SOLVED":
                    pairs.append(float(right["solver_s"]) / float(left["solver_s"]))
            if pairs:
                wins = sum(factor > 1 for factor in pairs)
                print(f"{candidate} won {wins}/{len(pairs)} jointly verified pairs against {reference}. "
                      f"The median solver speedup was {median(pairs):.3f}×.\n")

        print("Individual times are in seconds as solver / verification / total. Blank cells are unfinished trials.\n")
        print("| Case | Trial | " + " | ".join(variants) + " |")
        print("|---|---:|" + "---:|" * len(variants))
        for case, trial in keys:
            values = []
            for variant in variants:
                row = indexed.get((case, trial, variant))
                values.append(result_text(row) if row else "")
            print(f"| {case} | {trial + 1} | " + " | ".join(values) + " |")
        print()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("trials", type=Path)
    cli.add_argument("--candidate", default="ryzen-final")
    cli.add_argument("--against", action="append", default=[])
    args = cli.parse_args()
    with args.trials.open(newline="") as source:
        report(list(csv.DictReader(source)), args.candidate, args.against)


if __name__ == "__main__":
    main()
