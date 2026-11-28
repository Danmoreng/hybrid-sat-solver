"""Summarize checked final Frobenius runs and the published reference ladder."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "benchmarks/frobenius"


def read(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def summary(rows):
    events = {row["event"] for row in rows}
    if len(events) != 1:
        raise ValueError("the final trials for a case disagree on their event")
    event, = events
    cutoff, = {float(row["timeout_s"]) for row in rows}
    if event == "SOLVED":
        if any(row["verified"] != "True" for row in rows):
            raise ValueError("unverified answer in the final sum")
        return event, median(float(row["solver_s"]) for row in rows), cutoff
    if event not in {"TIMEOUT", "SKIPPED"}:
        raise ValueError(f"unexpected final event {event}")
    return event, None, cutoff


def label(case):
    event, seconds, cutoff = case
    if event == "SKIPPED":
        return "skipped"
    if event == "TIMEOUT":
        return f">{cutoff:g}"
    return f"{seconds:.6f}"


def factor(challenger, reference):
    state, elapsed, cutoff = challenger
    old_state, old_elapsed, old_cutoff = reference
    if state == old_state == "SOLVED":
        return "", old_elapsed / elapsed
    if state == "SOLVED" and old_state == "TIMEOUT":
        return ">", old_cutoff / elapsed
    if state == "TIMEOUT" and old_state == "SOLVED":
        return "<", old_elapsed / cutoff
    return "", None


def factor_text(prefix, number):
    return f"{prefix}{number:.3g}×" if number else "–"


def par2(lane):
    return sum(seconds if state == "SOLVED" else 2 * cutoff for state, seconds, cutoff in lane.values())


def solved(lane):
    return sum(case[0] == "SOLVED" for case in lane.values())


def wins(challenger, reference):
    pairs = [factor(challenger[k], reference[k])[1] for k in challenger
             if challenger[k][0] == reference[k][0] == "SOLVED"]
    return sum(item > 1 for item in pairs), len(pairs), median(pairs)


def numeric(text):
    return None if text in ("timeout", "skipped", "") else float(text)


def frobenius_gap(witness, kissat, author_kissat, author_frobenius):
    inequality, speedup = factor(witness, kissat)
    if speedup is None or author_kissat is None or author_frobenius is None:
        return "–"
    return factor_text({">": "<", "<": ">", "": ""}[inequality], author_kissat / author_frobenius / speedup)


def historical(value, cutoff):
    return {
        "timeout": ("TIMEOUT", None, cutoff),
        "skipped": ("SKIPPED", None, cutoff),
    }.get(value) or ("SOLVED", float(value), cutoff)


def generate(trials):
    grouped = defaultdict(list)
    for row in trials:
        grouped[row["run"], row["variant"], row["case"]].append(row)

    def lane(run, variant):
        return {case: summary(rows) for (group, tag, case), rows in grouped.items()
                if group == run and tag == variant}

    cnf = lane("final-cnf", "adaptive")
    aig = lane("final-aig", "adaptive")
    kissat = lane("final-kissat", "kissat")
    kissat.update(lane("final-kissat-fast", "kissat"))
    kissat.update(lane("m26-kissat", "kissat"))
    mix = lane("final-mixed", "adaptive")
    mix_kissat = lane("final-mixed", "kissat")
    public = {int(row["k"]): row for row in read(DATA / "baseline-sha.csv")}
    mixed_base = {row["instance"]: row for row in read(DATA / "baseline-mixed.csv")}
    if any(len(track) != 32 for track in (cnf, aig, kissat)) or len(mix) != 30 or mix.keys() != mix_kissat.keys():
        raise ValueError("complete both SHA ladders, the Kissat reference and the mixed pairs first")

    base_cnf = {k: historical(row["hybrid_cnf_s"], 300) for k, row in public.items()}
    base_aig = {k: historical(row["hybrid_aig_s"], 300) for k, row in public.items()}
    lines = [
        "# M21–M32 Final Benchmark Results",
        "",
        "The final adaptive build ran on CPU 4 of an Intel Core i7-8750H. Kissat 4.0.4 ran on the same",
        "core and used identical CNF bytes. The SHA series allowed 300 seconds per trial and stopped",
        "after three consecutive timeouts. Independent checks verified each SHA witness against the original",
        "formula or circuit and recomputed the digest. The mixed suite used a 30 s limit",
        "and independently checked SAT models and UNSAT proofs. The CSV records individual timings, verification time,",
        "total time, RSS, and proof sizes. [Individual trials](final-trials.csv)",
        "",
        "The measured revision is 52583cd. Release and ASan/UBSan each passed all 12 test targets",
        "before the final run. [Final build and invocation](m32.md)",
        "",
        "| Series | Candidate verified | Candidate PAR-2, s | Reference verified | Reference PAR-2, s |",
        "|---|---:|---:|---:|---:|",
        f"| SHA CNF vs. release | {solved(cnf)}/32 | {par2(cnf):.3f} | {solved(base_cnf)}/32 | {par2(base_cnf):.3f} |",
        f"| SHA AIG vs. release | {solved(aig)}/32 | {par2(aig):.3f} | {solved(base_aig)}/32 | {par2(base_aig):.3f} |",
        f"| SHA CNF vs. local Kissat | {solved(cnf)}/32 | {par2(cnf):.3f} | {solved(kissat)}/32 | {par2(kissat):.3f} |",
        f"| Mixed vs. local Kissat | {solved(mix)}/30 | {par2(mix):.3f} | {solved(mix_kissat)}/30 | {par2(mix_kissat):.3f} |",
        "",
    ]
    for name, challenger, reference in (("SHA CNF", cnf, kissat), ("Mixed CNFs", mix, mix_kissat)):
        win, pairs, med = wins(challenger, reference)
        lines += [f"{name} vs. Kissat. The candidate won {win} of {pairs} jointly verified cases. "
                  f"The median paired speedup was {med:.3g}×.", ""]
    lines += [
        "## Public SHA CNFs",
        "",
        "The local speedup is local Kissat time divided by local candidate time. The remaining gap divides",
        "the Frobenius advantage over Kissat on the Ryzen 9 5950X by that local speedup. Inequality signs",
        "mark bounds from timeouts. Skipped cases contribute 600 s to PAR-2.",
        "",
        "The release column comes from the historical 300 s series with different cases running",
        "concurrently on physical cores. The isolated 12-bit release pair had remaining gap factors",
        "of about 35 and 88. The 12-bit Kissat result comes from M26. [Isolated baseline pairs](baseline-kissat-pairs.csv) · [M26 trials](m26-trials.csv)",
        "",
        "| Bits | Release, s | Candidate, s | Local Kissat, s | Speedup | Release gap to tweet / update | Candidate gap to tweet / update |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for k, reference in public.items():
        key = f"k{k:02d}"
        author = numeric(reference["published_kissat_cnf_s"])
        published = [numeric(reference[name]) for name in ("tweet_cnf_s", "updated_cnf_s")]
        old_gap = " / ".join(frobenius_gap(base_cnf[k], kissat[key], author, time) for time in published)
        new_gap = " / ".join(frobenius_gap(cnf[key], kissat[key], author, time) for time in published)
        lines.append(f"| {k} | {label(base_cnf[k])} | {label(cnf[key])} | {label(kissat[key])} | "
                     f"{factor_text(*factor(cnf[key], kissat[key]))} | {old_gap} | {new_gap} |")
    lines += [
        "",
        "## Public SHA AIGs",
        "",
        "The published AIG times are from the Ryzen 9 5950X. Direct timing comparisons span different",
        "hardware. Conversion for the local Kissat-from-AIG controls is reported separately",
        "in [M21](m21.md) and [M24](m24.md).",
        "",
        "| Bits | Release, s | Candidate, s | Frobenius tweet, s | Frobenius update, s |",
        "|---:|---:|---:|---:|---:|",
    ]
    for k, reference in public.items():
        lines.append(f"| {k} | {label(base_aig[k])} | {label(aig[f'k{k:02d}'])} | "
                     f"{label(historical(reference['tweet_aig_s'], 300))} | "
                     f"{label(historical(reference['updated_aig_s'], 300))} |")
    lines += [
        "",
        "## Public Mixed CNFs",
        "",
        "| Case | Historical release, s | Candidate, s | Local Kissat, s | Speedup |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, row in mixed_base.items():
        old = row["hybrid_s"] if row["hybrid_status"] == "SOLVED" else "timeout"
        lines.append(f"| {name} | {label(historical(old, 30))} | {label(mix[name])} | "
                     f"{label(mix_kissat[name])} | {factor_text(*factor(mix[name], mix_kissat[name]))} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = read(args.trials)
    rows.extend(read(DATA / "m26-trials.csv"))
    args.output.write_text(generate(rows))


if __name__ == "__main__":
    main()
