# Ryzen-Messungen reproduzieren

Die Ryzen-Versuche verwenden einen Linux-x86-64-Checkout. Auf dem Ryzen 5 7600 war CPU 5 für sämtliche Solver- und Prüferläufe reserviert. `lscpu -e=CPU,CORE,SOCKET,ONLINE` und `cat /sys/devices/system/cpu/cpu5/topology/thread_siblings_list` zeigen die Zuordnung. Auf einem anderen Rechner eine passende logische CPU wählen und für alle verglichenen Varianten beibehalten.

## Eingaben und Build

Der [Messbericht](ryzen7600.md) nennt Quellstände, Programme, Flags und erwartete SHA-256-Werte. `.deps/lukehutch-SAT-benchmarks` muss den Benchmark-Commit `96b57c7b7e3ed8261f5b647f6253edf97d0c2528` enthalten. `prepare` prüft die Git-Blobs und die entpackten Daten gegen das [Eingabemanifest](manifest.json). Die übertragene Referenz unter `build/frobenius-reference/` enthält Kissat 4.0.4 und den AIG-Konverter. Das Intel-Endbuild liegt unter `build/frobenius-final/hybrid-sat`.

```bash
export SAT_CPU=5
git status --short --branch
lscpu -e=CPU,CORE,SOCKET,ONLINE
python3 tools/bench/frobenius.py prepare
sha256sum build/frobenius-reference/{hybrid-sat,kissat} build/frobenius-final/hybrid-sat

export PATH="/usr/bin:$PATH" CC=/usr/bin/gcc CXX=/usr/bin/g++
python3 tools/build_deps.py --jobs 6 --cms-dynamic
cmake --preset release
cmake --build --preset release --parallel 6
ctest --preset release
cmake --preset debug -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
cmake --build --preset debug --parallel 6
ctest --preset debug
```

`--cms-dynamic` verwendet auf Manjaro die installierten GMP- und zlib-Bibliotheken für CryptoMiniSat. In der Sandbox setzte der Ryzen-Lauf `ASAN_OPTIONS=detect_leaks=0` beim Aufbau der Sanitizer-Abhängigkeit und beim Debug-Test. AddressSanitizer und UndefinedBehaviorSanitizer sind Bestandteile des Debug-Builds. Rust 1.93.1 reproduziert mit `python3 tools/bench/frobenius_fresh.py --ryzen development --cnf-layout direct --rustc /pfad/zu/rustc` die frischen Entwicklungseingaben. Für den eingefrorenen Holdout denselben Befehl mit `--ryzen holdout` ausführen.

`build/ryzen7600-baseline/` enthält das eingefrorene Release vom Transfer-HEAD `b6a380c46846353855e6857c7ba9d81a47a134ae`. Ein Neubau dieses Stands braucht einen getrennten Checkout und die gepinnten CaDiCaL-Bibliotheken aus demselben Abhängigkeitsbuild. Solver, Buildnachweis und `compile_commands.json` aus dessen Release nach `build/ryzen7600-baseline/` kopieren. Beim Neuaufbau die lokale Binärdatei mit ihrem Hash protokollieren.

## Kurzer geprüfter Vergleich

```bash
out=results/ryzen7600-repro
base='ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive'
winner='ryzen-final candidate --frobenius=ryzen'
kissat='kissat kissat'
bench=(taskset -c "$SAT_CPU" python3 tools/bench/frobenius.py run)

"${bench[@]}" cnf "$out/cnf" 8 12 --cpu "$SAT_CPU" --timeout 60 --repetitions 3 \
    --variant "$base" --variant "$winner" --variant "$kissat"
"${bench[@]}" aig "$out/aig" 20 21 24 --cpu "$SAT_CPU" --timeout 10 --repetitions 3 \
    --variant "$base" --variant "$winner"
python3 tools/bench/frobenius.py export "$out/trials.csv" "$out/cnf" "$out/aig"
python3 tools/bench/frobenius_ryzen_summary.py "$out/trials.csv" --against ryzen-base --against kissat
```

Der Läufer prüft Modelle gegen die Original-CNF oder den Original-AIG und prüft bei SHA zusätzlich den Digest. Die gemischte Suite prüft UNSAT-Zertifikate unabhängig. Die Zusammenfassung enthält die Solverzeit, die Prüfdauer und die Summe pro Versuch. Der Läufer setzt bestehende Laufordner mit identischem Aufruf fort.

## Abschlussreihen

Für den 300-s-Vergleich muss der Release über alle Läufe denselben SHA-256-Wert haben. Die beständig gespeicherten Ergebnisordner werden der Reihe nach mit identischen Aufrufen wieder aufgenommen. Die ersten Builds und die unabhängigen Prüfer müssen vorher erfolgreich getestet sein.

```bash
out=results/ryzen7600-final
sha256sum build/release/hybrid-sat build/ryzen7600-baseline/hybrid-sat
"${bench[@]}" mixed "$out/mixed" --cpu "$SAT_CPU" --timeout 30 --repetitions 1 \
    --variant "$winner" --variant "$kissat"
"${bench[@]}" cnf "$out/cnf" --cpu "$SAT_CPU" --timeout 300 --repetitions 1 --stop 3 \
    --variant "$base" --variant "$winner" --variant "$kissat"
"${bench[@]}" aig "$out/aig" --cpu "$SAT_CPU" --timeout 300 --repetitions 1 --stop 3 \
    --variant "$base" --variant "$winner"
python3 tools/bench/frobenius.py export "$out/final-trials.csv" "$out/mixed" "$out/cnf" "$out/aig"
python3 tools/bench/frobenius_ryzen_summary.py "$out/final-trials.csv" --against ryzen-base --against kissat
```

Nach drei aufeinanderfolgenden Timeouts werden weitere Fälle der jeweiligen SHA-Variante als ausgelassen erfasst. Für Timeout und Auslassung berechnet der Bericht je 600 s PAR-2 bei SHA sowie 60 s für Timeouts der gemischten Suite. Ein unterbrochener Versuch ohne Ergebnisdatei bleibt bis zur Wiederaufnahme offen.
