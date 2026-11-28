"""Chart public time to witness separately from independently verified fixed work."""
import argparse
import math
from pathlib import Path
from statistics import median

from ryzen_benchmark_chart import (
    BLUE, CARD_WIDTH, GOLD, GRID, MUTED, PURPLE, RUST, TEAL,
    Figure, Point, Series, read, reference_ladder, require,
)

COMBINED = (
    ("cnf", "ascending", "Current CNF · ascending", BLUE, "circle", ""),
    ("cnf", "bit-reversed", "Current CNF · bit-reversed", BLUE, "square", "4 4"),
    ("aig", "ascending", "Current AIG · ascending", PURPLE, "circle", ""),
    ("aig", "bit-reversed", "Current AIG · bit-reversed", PURPLE, "square", "4 4"),
)
EARLY = (
    ("aig", "early-ascending", "Current AIG · early JIT · asc.", GOLD, "circle", ""),
    ("aig", "early-bit-reversed", "Current AIG · early JIT · reversed", GOLD, "square", "4 4"),
)


def time_to_witness(rows):
    series = []
    hashes = {}
    require(len({row["binary_sha256"] for row in rows}) == 1,
            "public search orders must be measured with the same binary")
    for track, variant, label, color, shape, dash in COMBINED:
        selected = [(int(row["width"]), row) for row in rows
                    if row["track"] == track and row["order"] == variant and row["trial"] == "0"]
        require(len(selected) == 32 and {width for width, _ in selected} == set(range(1, 33)),
                f"incomplete or duplicate public {track} ladder for {variant}")
        require(all(row["event"] in ("SOLVED", "TIMEOUT") and
                    (row["event"] != "SOLVED" or row["digest_verification"] == "VERIFIED" and float(row["solver_s"]) > 0)
                    for _, row in selected), f"invalid or unverified {track} solve")
        for width, row in selected:
            require(row["cpu"] == "5" and row["timeout_s"] == "300", "different local solve protocol")
            prior = hashes.setdefault((track, width), row["input_sha256"])
            require(row["input_sha256"] == prior, "search orders used different inputs")
        points = {width: Point(row["event"], float(row["solver_s"]) if row["event"] == "SOLVED" else None)
                  for width, row in selected}
        series.append(Series(label, color, shape, points, dash))
    return series


def throughput_points(rows, band, series, count, expected_widths):
    results = []
    for track, variant, label, color, shape, dash in series:
        groups = {}
        for row in rows:
            if row["band"] != band or row["track"] != track or row["variant"] != variant:
                continue
            require(row["profile"] == "production" and row["cpu"] == "5" and int(row["count"]) == count,
                    "inconsistent interval protocol")
            if row["event"] != "SOLVED":
                continue
            require(int(row["assignments"]) == count and row["hits"] == row["expected_hits"] and
                    row["checksum"] == row["expected_checksum"], "unverified interval fingerprint")
            evaluated = float(row["eval_seconds"])
            recorded = float(row["assignments_s"])
            require(evaluated > 0 and math.isclose(count / evaluated, recorded), "inconsistent throughput")
            groups.setdefault(int(row["case"][1:]), []).append(recorded / 1e6)
        require(set(groups) == expected_widths, f"missing {band} samples for {label}")
        if variant.startswith("early-"):
            groups = {width: values for width, values in groups.items() if width in (18, 19)}
        results.append((label, color, shape, dash,
                        {width: (median(values), min(values), max(values)) for width, values in groups.items()}))
    return results


def throughput_panel(fig, x, y, title, subtitle, results, widths):
    fig.panel(x, y, title, subtitle)
    left, right = x + 75, x + CARD_WIDTH - 30
    top, bottom = y + 92, y + 273
    peak = max(high for _, _, _, _, points in results for _, _, high in points.values())
    step = 10 if peak > 30 else 5 if peak > 15 else 2
    ceiling = math.ceil(peak / step) * step

    def px(width):
        return left + (right - left) * (width - min(widths)) / (max(widths) - min(widths))

    def py(rate):
        return bottom - (bottom - top) * rate / ceiling

    for rate in range(0, ceiling + 1, step):
        height = py(rate)
        fig.line(left, height, right, height, GRID)
        fig.text(left - 12, height + 4.5, str(rate), 13, MUTED, anchor="end")
    for width in sorted(widths):
        position = px(width)
        fig.line(position, top, position, bottom, GRID)
        fig.text(position, bottom + 19, str(width), 13, MUTED, anchor="middle")
    fig.text((left + right) / 2, bottom + 40, "Unknown nonce bits (k)", 14, MUTED, anchor="middle")
    for index, (label, color, shape, dash, stats) in enumerate(results):
        shift = (index - (len(results) - 1) / 2) * 2
        for width, (middle, low, high) in sorted(stats.items()):
            coord = px(width) + shift
            if width - 1 in stats:
                fig.line(px(width - 1) + shift, py(stats[width - 1][0]), coord, py(middle), color, 2, dash)
            fig.line(coord, py(low), coord, py(high), color, 1)
            for edge in (low, high):
                fig.line(coord - 2.5, py(edge), coord + 2.5, py(edge), color, 1)
            fig.mark(coord, py(middle), shape, color,
                     f"{label} · {width} bits · median {middle:.2f} M/s · range {low:.2f}–{high:.2f} M/s")
        lx, ly = x + 26 + (index % 2) * 304, y + (328 if len(results) > 4 else 342) + (index // 2) * 24
        fig.line(lx, ly - 5, lx + 28, ly - 5, color, 2, dash)
        fig.mark(lx + 14, ly - 5, shape, color)
        fig.text(lx + 37, ly, label, 14, MUTED)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--solves", type=Path, required=True)
    cli.add_argument("--intervals", type=Path, required=True)
    cli.add_argument("--reference", type=Path, default=Path(__file__).resolve().parents[2] /
                     "benchmarks/frobenius/published-5950x-sha.csv")
    args = cli.parse_args()
    ladders = read(args.solves)
    intervals = read(args.intervals)
    reference = read(args.reference)
    fig = Figure()
    fig.svg[1] = '<title id="title">SHA-256 search order and fixed-work throughput</title>'
    fig.svg[2] = ('<desc id="description">Four panels show public time to first verified witness and '
                  'three fixed-work throughput bands. Lines distinguish ascending and bit-reversed search. '
                  'The published Frobenius reference is included only for solve time.</desc>')
    fig.text(26, 62, "SHA-256 search order and throughput", 43, bold=True)
    fig.text(28, 100, "Paired runs on Ryzen 5 7600 CPU 5  ·  Same input within each pair", 20, MUTED)
    cold = time_to_witness(ladders)
    cold.extend((Series("Frobenius CNF · 5950X", TEAL, "hexagon", reference_ladder(reference, "frobenius_cnf_s")),
                 Series("Frobenius AIG · 5950X", RUST, "diamond", reference_ladder(reference, "frobenius_aig_s"))))
    fig.runtime_panel(24, 146, "A · Time to first verified witness", "Cold solver wall time · logarithmic scale", cold)
    for x, y, band, title, width, count, options in (
        (688, 146, "wide", "B · Fixed-work throughput", range(24, 33), 8_388_608, COMBINED),
        (24, 554, "sustained", "Sustained throughput", range(28, 33), 134_217_728, COMBINED),
        (688, 554, "short", "AIG crossover and short work", range(17, 22), 65_536, COMBINED + EARLY),
    ):
        widths = set(width)
        throughput_panel(fig, x, y, title, f"{count:,} assignments per interval  ·  Evaluator throughput (M assignments/s)",
                         throughput_points(intervals, band, options, count, widths), widths)
    fig.text(26, 976, "Throughput points show medians and full ranges across two counter windows. Early JIT applies at 18–19 bits.",
             14, MUTED)
    fig.text(26, 1003, "Frobenius solve times are author-reported on different hardware. Solver wall time excludes the independent checker.",
             14, MUTED)
    fig.finish(args.output)


if __name__ == "__main__":
    main()
