# Frobenius-Messbasis für M21–M32

Der Ausgangsbuild aus `17369d0` und Kissat 4.0.4 wurden vor dem ersten Neubau unter `build/frobenius-reference/` gesichert. Die Hashes, Buildoptionen und 94 öffentlichen Eingaben stehen im [Manifest](manifest.json). Der ursprüngliche SHA-Lauf und die 30er-Messung liefen teilweise parallel über mehrere physische Kerne. Die vier [isolierten Kissat-Kontrollen](baseline-kissat-pairs.csv) liefen nacheinander auf CPU 4 des Intel Core i7-8750H. CPU 10 ist deren SMT-Geschwister. Vergleichsläufe dieser Reihe verwenden CPU 4 und starten die Varianten pro Fall abwechselnd.

| Historische Messung | Hybrid-SAT | Kissat | Frobenius |
|---|---:|---:|---:|
| SHA CNF, 300 s | 15/32 | 15/32 beim Autor | 32/32 |
| SHA AIG, 300 s | 14/32 | | 32/32 |
| SHA CNF, 12 Bit, isoliert | 7,355 s | 42,148 s lokal | 109,71 / 43,27 ms beim Autor |
| Gemischte CNFs, 30 s | 22/30, PAR-2 510,03 s | 24/30, PAR-2 415,56 s | |

Entscheidungen stehen in [M21](m21.md) und [M22](m22.md). Einzelwerte der [SHA-Reihe](baseline-sha.csv) und der [gemischten CNFs](baseline-mixed.csv). Die veröffentlichten SHA-Zeiten stammen vom Ryzen 9 5950X. Die ältere und neuere SHA-Tabelle verwenden dieselben Eingaben. Bei elf gemischten Fällen weicht die öffentliche Anzahl der Variablen von der älteren Tabelle ab.

## Reproduktion

```sh
python3 tools/bench/frobenius.py prepare
python3 tools/bench/frobenius.py run aig results/frobenius-m21-m32/example 2 8 11 12 14 \
  --timeout 10 --cpu 4 --repetitions 3 --variant 'release reference' \
  --variant 'candidate candidate --packed=timed' --variant 'kissat kissat'
```

`prepare` liest die komprimierten Git-Blobs am festgelegten Commit. Für einen Vergleich auf den veröffentlichten CNF-Bytes `aig` durch `cnf` ersetzen und den AIG-spezifischen Schalter entfernen. `mixed` verwendet für beide Solver prüfbare Beweise bei UNSAT. `fresh` benötigt die Eingaben aus `python3 tools/bench/frobenius_fresh.py`, erzeugt mit Rust 1.93.1. Die frischen Fälle liegen in getrennten Entwicklungs- und Kontrollgruppen. Zur Solverzeit kommen Eingabeprüfung und SHA-Digest-Prüfung als gesonderte Kosten hinzu. Bei Kissat ab AIG zählt die Konvertierung zur Solverzeit. Ein bestehender Lauf lässt sich mit identischem Aufruf fortsetzen. Für die lange Reihe markiert `--stop 3` Fälle nach drei Timeouts je Variante als ausgelassen.
