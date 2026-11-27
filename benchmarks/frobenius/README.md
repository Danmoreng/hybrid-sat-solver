# Frobenius-Messbasis für M21–M32

Der Ausgangsbuild aus `17369d0` und Kissat 4.0.4 wurden vor dem ersten Neubau unter `build/frobenius-reference/` gesichert. Die Hashes, Buildoptionen und 94 öffentlichen Eingaben stehen im [Manifest](manifest.json). Der ursprüngliche SHA-Lauf und die 30er-Messung liefen teilweise parallel über mehrere physische Kerne. Die vier [isolierten Kissat-Kontrollen](baseline-kissat-pairs.csv) liefen nacheinander auf CPU 4 des Intel Core i7-8750H. CPU 10 ist deren SMT-Geschwister. Vergleichsläufe dieser Reihe verwenden CPU 4 und starten die Varianten pro Fall abwechselnd.

| Historische Messung | Hybrid-SAT | Kissat | Frobenius |
|---|---:|---:|---:|
| SHA CNF, 300 s | 15/32 | 15/32 beim Autor | 32/32 |
| SHA AIG, 300 s | 14/32 | | 32/32 |
| SHA CNF, 12 Bit, isoliert | 7,355 s | 42,148 s lokal | 109,71 / 43,27 ms beim Autor |
| Gemischte CNFs, 30 s | 22/30, PAR-2 510,03 s | 24/30, PAR-2 415,56 s | |

Die veröffentlichten SHA-Zeiten stammen vom Ryzen 9 5950X. Die ältere und neuere SHA-Tabelle verwenden dieselben Eingaben. Bei elf gemischten Fällen weicht die öffentliche Anzahl der Variablen von der älteren Tabelle ab. [SHA-Einzelwerte](baseline-sha.csv) · [Gemischte CNFs](baseline-mixed.csv)

## Reproduktion

```sh
python3 tools/bench/frobenius.py prepare
python3 tools/bench/frobenius.py run aig results/frobenius-m21-m32/example 2 8 11 12 14 \
  --timeout 10 --cpu 4 --repetitions 3 --variant 'release reference' \
  --variant 'candidate candidate --packed=timed' --variant 'kissat kissat'
```

`prepare` liest die komprimierten Git-Blobs am festgelegten Commit. Für einen Vergleich auf den veröffentlichten CNF-Bytes `aig` durch `cnf` ersetzen und den AIG-spezifischen Schalter entfernen. `mixed` verwendet für beide Solver prüfbare Beweise bei UNSAT. `fresh` benötigt die Eingaben aus `python3 tools/bench/frobenius_fresh.py`, erzeugt mit Rust 1.93.1. Die frischen Fälle liegen in getrennten Entwicklungs- und Kontrollgruppen. Zur Solverzeit kommen Eingabeprüfung und SHA-Digest-Prüfung als gesonderte Kosten hinzu. Bei Kissat ab AIG zählt die Konvertierung zur Solverzeit. Ein bestehender Lauf lässt sich mit identischem Aufruf fortsetzen. Für die lange Reihe markiert `--stop 3` Fälle nach drei Timeouts je Variante als ausgelassen.

## Entscheidungen und Endmessung

[Abschlussbericht](final.md) · [Geprüfte Endmessungen](final-trials.csv)

| Versuch | Entscheidung |
|---|---|
| [M21](m21.md) Zeitbegrenzte AIG-Suche | Übernommen im Frobenius-Profil |
| [M22](m22.md) Vorgezogene AIG-Auswertung | Verworfen |
| [M23](m23.md) Kompakter Speicherplan | Skalar verworfen, Gruppierung mit M24 weiterverwendet |
| [M24](m24.md) AVX2-Kern | Optional, im Profil mit CPU-Erkennung und portablem Rückweg |
| [M25](m25.md) Präfixblöcke | Verworfen |
| [M26](m26.md) Rekonstruktion großer CNFs | Übernommen im Frobenius-Profil |
| [M27](m27.md) Wortoperationen | Verworfen |
| [M28](m28.md) Ausgangspropagation und Stapelmasken | Verworfen |
| [M29](m29.md) Affine Rücksubstitution | Dünn besetzter Kern übernommen, gepackter Kern optional |
| [M30](m30.md) Grad-zwei-Zertifikate | Bestehende Option im Profil zugeschaltet |
| [M31](m31.md) Arithmetischer CNF-Beweis | Übernommen im Frobenius-Profil |
| [M32](m32.md) Budgetaufteilung | Übernommen als explizites Profil |

Vom eingefrorenen Endbuild auf CPU 4, mit je einer Wiederholung je Eingabe:

```sh
candidate='adaptive build/frobenius-final/hybrid-sat --frobenius=adaptive'
out=results/frobenius-m21-m32
taskset -c 4 python3 tools/bench/frobenius.py run mixed "$out/final-mixed" \
  --timeout 30 --repetitions 1 --variant "$candidate" --variant 'kissat kissat'
taskset -c 4 python3 tools/bench/frobenius.py run cnf "$out/final-cnf" \
  --timeout 300 --repetitions 1 --stop 3 --variant "$candidate"
taskset -c 4 python3 tools/bench/frobenius.py run aig "$out/final-aig" \
  --timeout 300 --repetitions 1 --stop 3 --variant "$candidate"
taskset -c 4 python3 tools/bench/frobenius.py run cnf "$out/final-kissat" \
  1 3 4 5 6 7 9 10 $(seq 13 32) --timeout 300 --repetitions 1 --stop 3 --variant 'kissat kissat'
taskset -c 4 python3 tools/bench/frobenius.py run cnf "$out/final-kissat-fast" \
  2 8 11 --timeout 300 --repetitions 3 --variant 'kissat kissat'
python3 tools/bench/frobenius.py export benchmarks/frobenius/final-trials.csv \
  "$out"/final-{mixed,cnf,aig,kissat,kissat-fast}
python3 tools/bench/frobenius_summary.py benchmarks/frobenius/final-trials.csv benchmarks/frobenius/final.md
```

Der 12-Bit-Kissat-Wert kommt aus dem direkten M26-Paar. Die Kurzreihe bei 2, 8 und 11 Bit ergänzt die Prüfdauern der isolierten Messbasis. Die exportierte CSV enthält Quell- und Binärhash, Prüfdauer, Gesamtkosten und Diagnostik.
