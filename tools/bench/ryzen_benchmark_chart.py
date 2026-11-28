"""Render the Ryzen benchmark overview from the versioned trial and reference CSVs."""
import argparse
import csv
from dataclasses import dataclass
from html import escape
import math
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "benchmarks/frobenius"
WIDTH, HEIGHT = 1356, 1030
CARD_WIDTH, CARD_HEIGHT = 644, 389
INK, MUTED, GRID, PAPER = "#16283f", "#465b73", "#dce5ef", "#f6f8fb"
BLUE, SLATE, RUST, PURPLE, TEAL = "#125bb8", "#62748b", "#b33e2a", "#7d3b9b", "#00746a"
GOLD = "#876000"


@dataclass(frozen=True)
class Point:
    event: str
    seconds: float | None


@dataclass(frozen=True)
class Series:
    label: str
    color: str
    shape: str
    points: dict[int, Point]
    dash: str = ""

    @property
    def solved(self):
        return sum(point.event == "SOLVED" for point in self.points.values())


def read(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def indexed(rows, track, variant, count, limit):
    selected = [row for row in rows if row["track"] == track and row["variant"] == variant]
    result = {row["case"]: row for row in selected}
    require(len(result) == len(selected) == count, f"Incomplete or duplicate {track}/{variant} trials")
    for row in selected:
        event = row["event"]
        outcomes = {"SOLVED", "TIMEOUT", "FILE_LIMIT"} if track == "mixed" else {"SOLVED", "TIMEOUT", "SKIPPED"}
        require(event in outcomes, f"Unexpected trial outcome {event}")
        require(float(row["timeout_s"]) == limit and row["cpu"] == "5" and row["trial"] == "0",
                f"Different measurement protocol for {track}/{variant}")
        if event == "SOLVED":
            require(row["verified"] == "True" and float(row["solver_s"]) > 0,
                    f"Unverified or invalid trial for {track}/{variant}")
    return result


def check_inputs(*variants):
    inputs = [{case: row["input_sha256"] for case, row in rows.items()} for rows in variants]
    require(all(mapping == inputs[0] for mapping in inputs[1:]), "Compared inputs have different SHA-256 hashes")


def ladder(rows):
    points = {}
    consecutive = 0
    for k in range(1, 33):
        row = rows[f"k{k:02d}"]
        event = row["event"]
        require((event == "SKIPPED") == (consecutive >= 3), f"Unexpected stopping outcome at k={k}")
        points[k] = Point(event, float(row["solver_s"]) if event == "SOLVED" else None)
        consecutive = 0 if event == "SOLVED" else consecutive + 1
    return points


def reference_ladder(rows, column):
    require([int(row["free_bits"]) for row in rows] == list(range(1, 33)), "Incomplete published SHA ladder")
    points = {}
    for row in rows:
        value = row[column]
        point = Point(value.upper(), None) if value in {"timeout", "skipped"} else Point("SOLVED", float(value))
        points[int(row["free_bits"])] = point
    return points


class Figure:
    def __init__(self):
        self.svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
            f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="title description">',
            '<title id="title">Hybrid SAT Solver benchmarks on the Ryzen 5 7600</title>',
            '<desc id="description">Four panels compare SHA-256 CNF and AIG solver times and verified mixed-suite '
            'outcomes. Published Ryzen 9 5950X measurements are identified separately. '
            'Open triangles mark timeouts and missing points denote skipped cases.</desc>',
            f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{PAPER}"/>',
            '<g font-family="DejaVu Sans, sans-serif">',
        ]

    def text(self, x, y, value, size=15, color=INK, *, bold=False, anchor="start"):
        weight = 700 if bold else 400
        self.svg.append(f'<text x="{x:.2f}" y="{y:.2f}" fill="{color}" font-size="{size}" '
                        f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>')

    def rect(self, x, y, width, height, color, *, radius=0, stroke="none", opacity=1):
        self.svg.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{height:.2f}" '
                        f'rx="{radius}" fill="{color}" stroke="{stroke}" opacity="{opacity}"/>')

    def line(self, x1, y1, x2, y2, color=GRID, width=1, dash=""):
        self.svg.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                        f'stroke="{color}" stroke-width="{width}" stroke-dasharray="{dash}" '
                        'stroke-linecap="round"/>')

    def mark(self, x, y, shape, color, label=""):
        title = f"<title>{escape(label)}</title>" if label else ""
        if shape in {"circle", "ring"}:
            fill = color if shape == "circle" else "white"
            radius = 3.0 if shape == "circle" else 4.8
            self.svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius}" fill="{fill}" '
                            f'stroke="{color}" stroke-width="1.5">{title}</circle>')
            return
        shapes = {
            "square": [(-3.8, -3.8), (3.8, -3.8), (3.8, 3.8), (-3.8, 3.8)],
            "diamond": [(0, -5.2), (5.2, 0), (0, 5.2), (-5.2, 0)],
            "triangle": [(0, -6.3), (5.9, 3.5), (-5.9, 3.5)],
            "hexagon": [(-4.1, -2.6), (0, -4.8), (4.1, -2.6), (4.1, 2.6), (0, 4.8), (-4.1, 2.6)],
        }
        points = " ".join(f"{x + dx:.2f},{y + dy:.2f}" for dx, dy in shapes[shape])
        fill = "white" if shape == "triangle" else color
        self.svg.append(f'<polygon points="{points}" fill="{fill}" stroke="{color}" '
                        f'stroke-width="1.7">{title}</polygon>')

    def panel(self, x, y, title, subtitle):
        self.rect(x, y, CARD_WIDTH, CARD_HEIGHT, "white", radius=16, stroke=GRID)
        self.text(x + 24, y + 37, title, 25, bold=True)
        self.text(x + 24, y + 63, subtitle, 15, MUTED)

    def runtime_panel(self, x, y, title, subtitle, series):
        self.panel(x, y, title, subtitle)
        left, right = x + 75, x + CARD_WIDTH - 30
        top, bottom = y + 92, y + 273

        def px(k):
            return left + (right - left) * (k - 1) / 31

        def py(seconds):
            return bottom - (bottom - top) * (math.log10(seconds) + 3) / (math.log10(570) + 3)

        for time, label in [(0.001, "1 ms"), (0.01, "10 ms"), (0.1, "100 ms"), (1, "1 s"),
                            (10, "10 s"), (100, "100 s"), (300, "300 s")]:
            level = py(time)
            self.line(left - 5, level, right + 5, level, "#9cacc0" if time == 300 else GRID,
                      1.3 if time == 300 else 1, "4 5" if time == 300 else "")
            self.text(left - 12, level + 4.5, label, 13, MUTED, anchor="end")
        for k in (1, 4, 8, 12, 16, 20, 24, 28, 32):
            coord = px(k)
            self.line(coord, top, coord, bottom, GRID)
            self.text(coord, bottom + 19, str(k), 13, MUTED, anchor="middle")
        self.text((left + right) / 2, bottom + 40, "Unknown nonce bits (k)", 14, MUTED, anchor="middle")

        timeouts = {
            k: [entry.label for entry in series if entry.points[k].event == "TIMEOUT"]
            for k in range(1, 33)
        }
        for entry in series:
            for k in range(2, 33):
                current, prior = entry.points[k], entry.points[k - 1]
                if current.seconds is not None and prior.seconds is not None:
                    self.line(px(k - 1), py(prior.seconds), px(k), py(current.seconds),
                              entry.color, 2 if entry.dash else 2.55, entry.dash)
        for entry in series:
            for k, point in entry.points.items():
                if point.seconds is not None:
                    self.mark(px(k), py(point.seconds), entry.shape, entry.color,
                              f"{entry.label} · {k} bits · {point.seconds:.6g} s")
                elif point.event == "TIMEOUT":
                    peers = timeouts[k]
                    shift = (peers.index(entry.label) - (len(peers) - 1) / 2) * 6
                    self.mark(px(k) + shift, py(300), "triangle", entry.color,
                              f"{entry.label} · {k} bits · 300 s timeout")
        legend_top = 328 if len(series) > 4 else 342
        for i, entry in enumerate(series):
            lx, ly = x + 26 + (i % 2) * 304, y + legend_top + (i // 2) * 24
            self.line(lx, ly - 5, lx + 28, ly - 5, entry.color, 2, entry.dash)
            self.mark(lx + 14, ly - 5, entry.shape, entry.color)
            self.text(lx + 37, ly, f"{entry.label}  ·  {entry.solved}/32", 14, MUTED)

    def mixed_panel(self, x, y, series, *, prior_validation=False):
        title = "Mixed CNF suite · prior validation" if prior_validation else "Mixed CNF suite"
        self.panel(x, y, title, "Ryzen 5 7600  ·  30 inputs  ·  30 s per case  ·  1 GiB proof cap")
        left, span = x + 25, 425
        for count in (0, 10, 20, 30):
            coord = left + count * span / 30
            self.line(coord, y + 112, coord, y + 326, GRID)
            self.text(coord, y + 101, str(count), 13, MUTED, anchor="middle")
        self.text(x + CARD_WIDTH - 25, y + 101, "PAR-2 (s)", 14, MUTED, anchor="end")
        for i, (label, color, rows) in enumerate(series):
            start = y + (120 + i * 61 if len(series) > 3 else 141 + i * 73)
            verified = [row for row in rows.values() if row["event"] == "SOLVED"]
            sat = sum(row["status"] == "SAT" for row in verified)
            unsat = sum(row["status"] == "UNSAT" for row in verified)
            require(sat + unsat == len(verified), "Mixed suite contains an invalid solved status")
            par2 = sum(float(row["solver_s"]) if row["event"] == "SOLVED" else 60 for row in rows.values())
            self.text(left, start, label, 16, bold=True)
            self.text(x + CARD_WIDTH - 25, start + 11, f"{par2:,.2f}", 20, color, bold=True, anchor="end")
            self.rect(left, start + 10, span, 13, "#eaf0f6")
            self.rect(left, start + 10, sat * span / 30, 13, color)
            self.rect(left + sat * span / 30, start + 10, unsat * span / 30, 13, color, opacity=.57)
            outcomes = [f"{sat + unsat}/30 verified", f"{sat} SAT / {unsat} UNSAT"]
            for event, noun in (("TIMEOUT", "timeout"), ("FILE_LIMIT", "file limit")):
                count = sum(row["event"] == event for row in rows.values())
                if count:
                    outcomes.append(f"{count} {noun}{'s' if count > 1 else ''}")
            self.text(left, start + 43, "  ·  ".join(outcomes), 13, MUTED)
        self.text(left, y + 366, "Each unverified case contributes 60 s to PAR-2. Lower is better.", 13, MUTED)

    def finish(self, output):
        self.svg += ["</g>", "</svg>"]
        output.write_text("\n".join(self.svg) + "\n", encoding="utf-8")


def generate(data, output, post_release=None, frontier=None, gemini=None, astra=None):
    frozen = read(data / "ryzen7600-final-trials.csv")
    cms = read(data / "ryzen7600-cryptominisat-full.csv")
    external = read(data / "published-5950x-sha.csv")
    cnf_ryzen = indexed(frozen, "cnf", "ryzen-final", 32, 300)
    cnf_base = indexed(frozen, "cnf", "ryzen-base", 32, 300)
    cnf_kissat = indexed(frozen, "cnf", "kissat", 32, 300)
    cnf_cms = indexed(cms, "cnf", "cryptominisat", 32, 300)
    aig_ryzen = indexed(frozen, "aig", "ryzen-final", 32, 300)
    aig_base = indexed(frozen, "aig", "ryzen-base", 32, 300)
    mixed_ryzen = indexed(frozen, "mixed", "ryzen-final", 30, 30)
    mixed_kissat = indexed(frozen, "mixed", "kissat", 30, 30)
    mixed_cms = indexed(cms, "mixed", "cryptominisat", 30, 30)
    check_inputs(cnf_ryzen, cnf_base, cnf_kissat, cnf_cms)
    check_inputs(aig_ryzen, aig_base)
    check_inputs(mixed_ryzen, mixed_kissat, mixed_cms)

    release_label = "Frozen Ryzen baseline"
    release_aig_label = "Frozen baseline · 7600"
    candidate_label = "Ryzen profile"
    title = "Hybrid SAT Solver benchmarks"
    mixed_series = []
    prior_cnf, prior_aig = [], []
    headline = ""
    if astra is not None and gemini is None:
        gemini = data.parent / "gemini-followup/confirmation.csv"
    if gemini is not None and frontier is None:
        frontier = data.parent / "frontier32"
    if frontier is not None and post_release is None:
        post_release = data.parent / "post-release/public-trials.csv"
    if post_release is not None:
        current = read(post_release)
        cnf_base = indexed(current, "cnf", "release", 32, 300)
        cnf_candidate = indexed(current, "cnf", "candidate", 32, 300)
        aig_base = indexed(current, "aig", "release", 32, 300)
        aig_candidate = indexed(current, "aig", "candidate", 32, 300)
        mixed_base = indexed(current, "mixed", "release", 30, 30)
        mixed_candidate = indexed(current, "mixed", "candidate", 30, 30)
        check_inputs(cnf_base, cnf_candidate, cnf_ryzen)
        check_inputs(aig_base, aig_candidate, aig_ryzen)
        check_inputs(mixed_base, mixed_candidate, mixed_ryzen)
        cnf_ryzen, aig_ryzen, mixed_ryzen = cnf_candidate, aig_candidate, mixed_candidate
        release_label = "Public release 748a9e3"
        release_aig_label = "Public release · 7600"
        candidate_label = "Post-release candidate"
        title = "Hybrid SAT Solver · Post-release benchmarks"
        mixed_series.append((release_label, SLATE, mixed_base))
    if frontier is not None:
        sha_trials = read(frontier / "public-trials.csv")
        mixed_trials = read(frontier / "mixed-trials.csv")
        cnf_final = indexed(sha_trials, "cnf", "candidate", 32, 300)
        aig_final = indexed(sha_trials, "aig", "candidate", 32, 300)
        mixed_final = indexed(mixed_trials, "mixed", "candidate", 30, 30)
        mixed_m50 = indexed(mixed_trials, "mixed", "m50", 30, 30)
        check_inputs(cnf_final, cnf_ryzen)
        check_inputs(aig_final, aig_ryzen)
        check_inputs(mixed_final, mixed_m50, mixed_ryzen)
        require(all(row["event"] == "SOLVED" and float(row["solver_s"]) <= 300
                    for row in (*cnf_final.values(), *aig_final.values())), "Frontier ladder is incomplete")
        prior_cnf.append(Series("Post-release M50", GOLD, "ring", ladder(cnf_ryzen), "3 4"))
        prior_aig.append(Series("Post-release M50 · 7600", GOLD, "ring", ladder(aig_ryzen), "3 4"))
        cnf_ryzen, aig_ryzen, mixed_ryzen = cnf_final, aig_final, mixed_final
        mixed_series = [("Post-release M50", GOLD, mixed_m50)]
        candidate_label = "Current"
        title = "Hybrid SAT Solver · 32/32 SHA frontier"

    if gemini is not None:
        confirmation = read(gemini)
        ladders = [row for row in confirmation if row["experiment"] == "public-ladders"]
        mixed = [row for row in confirmation if row["experiment"] == "mixed-suite"]
        cnf_current = indexed(ladders, "cnf", "candidate", 32, 300)
        aig_current = indexed(ladders, "aig", "candidate", 32, 300)
        if astra is not None:
            production = [{**row, "verified": str(row["digest_verification"] == "VERIFIED")}
                          for row in read(astra) if row["experiment"] == "production-verification"]
            cnf_current = indexed(production, "cnf", "default", 32, 300)
            aig_current = indexed(production, "aig", "default", 32, 300)
        mixed_current = indexed(mixed, "mixed", "candidate", 30, 30)
        check_inputs(cnf_ryzen, cnf_current)
        check_inputs(aig_ryzen, aig_current)
        check_inputs(mixed_ryzen, mixed_current)
        require(all(row["event"] == "SOLVED" and float(row["solver_s"]) <= 300
                    for row in (*cnf_current.values(), *aig_current.values())), "Current ladder is incomplete")
        cnf_seconds = float(cnf_current["k32"]["solver_s"])
        aig_seconds = float(aig_current["k32"]["solver_s"])
        headline = f"Current at 32 bits  ·  CNF {cnf_seconds:.1f} s  ·  AIG {aig_seconds:.1f} s"
        cnf_ryzen, aig_ryzen, mixed_ryzen = cnf_current, aig_current, mixed_current

    if gemini is None:
        prior_cnf.insert(0, Series(release_label, SLATE, "ring", ladder(cnf_base), "5 5"))
        prior_aig.insert(0, Series(release_aig_label, SLATE, "ring", ladder(aig_base), "5 5"))
    else:
        prior_cnf, prior_aig, mixed_series = [], [], []

    fig = Figure()
    fig.text(26, 62, title, 43, bold=True)
    fig.text(28, 100, "64-round SHA-256 nonce scaling and a mixed SAT/UNSAT suite", 20, MUTED)
    fig.text(1328, 99, "Single-core wall time · SHA plots use a log scale", 16, MUTED, anchor="end")
    if headline:
        fig.text(28, 128, headline, 16, BLUE, bold=True)
    fig.runtime_panel(24, 146, "SHA-256 CNF · Local", "Ryzen 5 7600  ·  Identical CNFs  ·  300 s per case", [
        *prior_cnf,
        Series(candidate_label, BLUE, "circle", ladder(cnf_ryzen)),
        Series("Kissat 4.0.4", RUST, "square", ladder(cnf_kissat)),
        Series("CryptoMiniSat 5.18.0", PURPLE, "diamond", ladder(cnf_cms)),
    ])
    fig.runtime_panel(688, 146, "SHA-256 CNF · Published reference", "Ryzen 9 5950X  ·  Author-reported  ·  300 s per case", [
        Series("Frobenius 1C", TEAL, "hexagon", reference_ladder(external, "frobenius_cnf_s")),
        Series("Kissat 4.0.4", RUST, "square", reference_ladder(external, "kissat_cnf_s")),
        Series("CryptoMiniSat 5.18.0", PURPLE, "diamond", reference_ladder(external, "cryptominisat_cnf_s")),
    ])
    fig.runtime_panel(24, 554, "SHA-256 AIG · Both hosts", "Direct AIG input  ·  Hardware shown in legend  ·  300 s per case", [
        *prior_aig,
        Series("Frobenius 1C · 5950X", TEAL, "hexagon", reference_ladder(external, "frobenius_aig_s")),
        Series(f"{candidate_label} · 7600", BLUE, "circle", ladder(aig_ryzen)),
    ])
    fig.mixed_panel(688, 554, [
        (candidate_label, BLUE, mixed_ryzen),
        *mixed_series,
        ("Kissat 4.0.4", RUST, mixed_kissat),
        ("CryptoMiniSat 5.18.0", PURPLE, mixed_cms),
    ], prior_validation=astra is not None)
    fig.mark(32, 971, "triangle", MUTED)
    fig.text(47, 976, "Open triangles are timeouts. Skipped cases have no point. Legends count verified cases. "
                        "Solver times exclude verification.", 14, MUTED)
    fig.text(26, 1003, "Local series use the same logical CPU in separate sessions. Published source: Luke Hutchison, SAT-benchmarks (96b57c7).", 14, MUTED)
    fig.finish(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--post-release", type=Path, help="matched public-release and candidate trial CSV")
    parser.add_argument("--frontier", type=Path, help="directory with the final public and mixed trial CSVs")
    parser.add_argument("--gemini", type=Path, help="Gemini follow-up confirmation CSV")
    parser.add_argument("--astra", type=Path, help="Astra production verification CSV")
    args = parser.parse_args()
    generate(args.data, args.output, args.post_release, args.frontier, args.gemini, args.astra)


if __name__ == "__main__":
    main()
