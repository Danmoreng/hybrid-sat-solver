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
        return "ausgelassen"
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
        "# Abschlussmessung M21–M32",
        "",
        "Der adaptive Endbuild lief auf CPU 4 des Intel Core i7-8750H. Kissat 4.0.4 lief auf demselben",
        "Kern und bei CNF auf identischen Eingabebytes. Die SHA-Reihen verwendeten 300 Sekunden je Lauf und",
        "Stopp nach drei aufeinanderfolgenden Timeouts. Pro SHA-Antwort wurden Originalmodell bzw. Originalschaltung",
        "und der rekonstruierte Digest unabhängig geprüft. Die gemischte Suite verwendete das 30-s-Limit",
        "mit unabhängig geprüften SAT-Modellen und UNSAT-Beweisen. Einzelzeiten, Prüfdauer, Gesamtkosten,",
        "RSS und Beweisbytes stehen in der CSV. [Einzelversuche](final-trials.csv)",
        "",
        "Der gemessene Quellstand ist 52583cd. Release und ASan/UBSan bestanden vor der Endmessung",
        "jeweils 12 von 12 Testzielen. [Endbuild und Aufruf](m32.md)",
        "",
        "| Reihe | Kandidat verifiziert | Kandidat PAR-2, s | Referenz verifiziert | Referenz PAR-2, s |",
        "|---|---:|---:|---:|---:|",
        f"| SHA CNF gegen Release | {solved(cnf)}/32 | {par2(cnf):.3f} | {solved(base_cnf)}/32 | {par2(base_cnf):.3f} |",
        f"| SHA AIG gegen Release | {solved(aig)}/32 | {par2(aig):.3f} | {solved(base_aig)}/32 | {par2(base_aig):.3f} |",
        f"| SHA CNF gegen Kissat lokal | {solved(cnf)}/32 | {par2(cnf):.3f} | {solved(kissat)}/32 | {par2(kissat):.3f} |",
        f"| Gemischt gegen Kissat lokal | {solved(mix)}/30 | {par2(mix):.3f} | {solved(mix_kissat)}/30 | {par2(mix_kissat):.3f} |",
        "",
    ]
    for name, challenger, reference in (("SHA CNF", cnf, kissat), ("Gemischte CNFs", mix, mix_kissat)):
        win, pairs, med = wins(challenger, reference)
        lines += [f"{name} gegen Kissat. {win} Siege auf {pairs} gemeinsam verifizierten Fällen. "
                  f"Median der gepaarten Faktoren {med:.3g}×.", ""]
    lines += [
        "## Öffentliche SHA-CNFs",
        "",
        "Faktor bedeutet Kissat lokal geteilt durch Kandidat lokal. Der Restfaktor dividiert den Vorteil von",
        "Frobenius gegenüber Kissat auf dem Ryzen 9 5950X durch diesen lokalen Faktor. Timeout-Schranken",
        "stehen mit Größer- bzw. Kleinerzeichen in der Tabelle. Ausgelassene Fälle gehen mit 600 s in PAR-2 ein.",
        "",
        "Die Release-Spalte stammt aus der historischen 300-s-Reihe mit gleichzeitig laufenden Fällen",
        "auf mehreren physischen Kernen. Im isolierten 12-Bit-Release-Paar lagen die Restfaktoren bei",
        "rund 35 und 88. Der 12-Bit-Kissat-Wert des Endvergleichs stammt aus M26. [Isolierte Ausgangspaare](baseline-kissat-pairs.csv) · [M26-Einzelversuche](m26-trials.csv)",
        "",
        "| Bits | Release, s | Kandidat, s | Kissat lokal, s | Faktor | Rest Release zum Tweet / aktuell | Rest Kandidat zum Tweet / aktuell |",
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
        "## Öffentliche SHA-AIGs",
        "",
        "Die veröffentlichten AIG-Zeiten stammen vom Ryzen 9 5950X. Der direkte Vergleich",
        "bleibt hardwareübergreifend. Die Konvertierung für die lokalen AIG-Kissat-Kontrollen",
        "ist separat bei [M21](m21.md) und [M24](m24.md) ausgewiesen.",
        "",
        "| Bits | Release, s | Kandidat, s | Frobenius Tweet, s | Frobenius aktuell, s |",
        "|---:|---:|---:|---:|---:|",
    ]
    for k, reference in public.items():
        lines.append(f"| {k} | {label(base_aig[k])} | {label(aig[f'k{k:02d}'])} | "
                     f"{label(historical(reference['tweet_aig_s'], 300))} | "
                     f"{label(historical(reference['updated_aig_s'], 300))} |")
    lines += [
        "",
        "## Gemischte öffentliche CNFs",
        "",
        "| Fall | Historisches Release, s | Kandidat, s | Kissat lokal, s | Faktor |",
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
