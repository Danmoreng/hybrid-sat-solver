# Arbeitsauftrag für Codex auf dem Ryzen 5 7600

**Ziel.** Auf dem Desktop zuerst den Intel-Endstand reproduzieren. Anschließend den Sprung von 20 auf 21 freie SHA-Bits untersuchen, den Aufwand der CNF-Rekonstruktion senken und AVX‑512 gegen unseren schnellsten AVX2-Kern messen. Am Ende soll ein anderer Nutzer aus dem Repository dieselben Eingaben, Aufrufe und verifizierten Ergebnisse erhalten können.

**Auftrag für den neuen Chat.** Arbeite M33–M42 der Reihe nach ab. Beginne mit dem kopierten Projektordner. Führe die Messungen lokal aus, implementiere die Versuche, prüfe Modelle und Beweise und entscheide anhand der Messungen über jede Änderung. Dokumentiere auch verworfene Varianten. Der Intel-Abschlussbericht und die früheren Messverzeichnisse dienen als unveränderliche Referenzen. Lege Desktop-Ergebnisse unter eigenen Namen ab. Die Übergabe endet mit einem geprüften Desktop-Bericht im Repository.

## Bezugswerte und zwei unterschiedliche Ziele

Der gemessene Intel-Quellstand ist `52583cd`. Commit `1ed5858` dokumentiert die abgeschlossene Messreihe. Der eingefrorene Solver liegt unter `build/frobenius-final/hybrid-sat`, SHA-256 `416aad3d9e958380e080e061d6beba9ec38173a08799514a6c519ad357e1f89d`. Das gemessene Profil ist `--frobenius=adaptive`. Der deutlich ältere Solver unter `build/frobenius-reference/hybrid-sat` dient im bisherigen Läufer unter anderem der AIG-Konvertierung für Kissat. [Intel-Ergebnisse](benchmarks/frobenius/final.md) · [Aufrufe und Profile](benchmarks/frobenius/README.md)

| Messung auf dem Intel i7-8750H | Ausgangspunkt für den Desktop |
|---|---|
| Öffentliche SHA-Reihe, 300 s | Hybrid CNF und AIG jeweils 20/32, Kissat CNF 15/32. Bei 21–23 Bit erreichte der Hybrid das Limit. |
| 12-Bit-CNF | Hybrid 0,275 s, Kissat 42,085 s. Lokaler Vorteil 153×. Über Kissat geschätzter Restabstand 1,31× zum Tweet und 3,31× zur späteren Tabelle. |
| 20-Bit-CNF | 0,673 s. Im adaptiven Suchpfad greift oberhalb von 20 freien Eingängen eine feste Grenze. |
| Gemischte 30 CNFs, 30 s | Hybrid 29/30, Kissat 24/30. PAR-2-Summe 75,23 s gegenüber 400,71 s. |

Die kurze CNF-Reihe misst vor allem, wie schnell der Solver die Schaltung rekonstruiert. Bei 12 Bit kostete allein der Aufbau im M26-Piloten rund 225 ms. Bei höheren Bitbreiten zählt der Durchsatz der Belegungssuche. Der 7600 unterstützt AVX2 und AVX‑512. Zen 4 verwendet intern 256-Bit-Datenpfade. Ein 512-Bit-Befehl kann Arbeit und Instruktionen einsparen, der Zeitgewinn hängt aber auch von Speicherzugriffen, Takt und Gattertyp ab. M24 erreichte auf Intel rund 1,4× mehr Durchsatz im AVX2-Kern als im gruppierten portablen Kern und zugleich fast identische Solverzeiten bei 12–14 Bit. Deshalb gelten zwei Messgrößen für SIMD, Belegungen pro Sekunde und verifizierte Gesamtzeit pro Instanz. [AMD Ryzen 5 7600](https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-5-7600.html) · [AMD zur Zen-4-Ausführung von AVX-512](https://www.amd.com/content/dam/amd/en/documents/products/epyc/4th-gen-epyc-processor-architecture-white-paper.pdf) · [M24](benchmarks/frobenius/m24.md) · [M26](benchmarks/frobenius/m26.md)

## M33 · Kopie prüfen und einen Ryzen-Messplatz einrichten

1. Im Wurzelverzeichnis der Kopie starten. Unter Linux x86-64 mit Bash arbeiten, da der Läufer CPU-Affinität und Linux-Prozesslimits verwendet. Bei virtualisiertem Linux Gastumgebung und sichtbare CPU-Funktionen dokumentieren. Vor dem ersten Build den Intel-Endbuild, Kissat, Manifeste und Altprotokolle lokalisieren. Diese Dateien können durch die Git-Ignore-Regeln in einem reinen Git-Checkout fehlen. Der vom Nutzer geplante vollständige Ordnertransfer enthält auch die versteckten Ordner `.git` und `.deps`. Ausführungsrechte und Symlinks prüfen.
2. Aus der erlaubten Affinitätsmaske einen wenig belasteten physischen Kern auswählen. Anhand von `lscpu -e` und `thread_siblings_list` die beiden logischen CPUs desselben Kerns bestimmen. Alle bewerteten Läufe nacheinander an dieselbe logische CPU binden, den SMT-Geschwisterthread für eigene Jobs freilassen. Keine Builds während einer Messung. CPU-Modell, Mikrocode, Kernel, Compiler, RAM, Leistungsprofil, Boost-, gegebenenfalls PBO-Einstellung und verfügbaren Temperatur-/Taktverlauf einmal festhalten. Kurzer Warmlauf, danach pro Versuch ein neuer Solverprozess. CPU-Nummer 4 war eine Intel-Einstellung.
3. Git- und Binär-Hashes protokollieren. Mit `lscpu` insbesondere `avx2`, `avx512f` und für spätere 256-Bit-EVEX-Versuche `avx512vl` feststellen. Die Solver-Tests müssen später auch tatsächlich den vom Betriebssystem freigegebenen Codepfad melden. Bei fehlendem AVX‑512 zunächst Kontext wie VM/CPU-Maske prüfen und die übrigen AVX2-Versuche fortsetzen.
4. Folgende Befehle vom kopierten Projekt aus ausführen. Für getrennte Build-Caches empfiehlt sich ein frischer Git-Worktree neben der Kopie. Beim Fortsetzen einen bereits angelegten Worktree wiederverwenden. Vorhandene uncommittete Nutzeränderungen in der Kopie gesondert berücksichtigen.

~~~bash
copy_root="$(pwd -P)"
git status --short --branch
git rev-parse HEAD
lscpu
lscpu -e=CPU,CORE,SOCKET,ONLINE
taskset -pc $$
sha256sum build/frobenius-final/hybrid-sat build/frobenius-reference/kissat
build/frobenius-reference/kissat --version
git worktree add -b perf/ryzen-7600 "../sat-solver-ryzen7600" HEAD
cd "../sat-solver-ryzen7600"
mkdir -p build/frobenius-final build/frobenius-reference .deps results/ryzen7600
cp -a "$copy_root/build/frobenius-final/hybrid-sat" build/frobenius-final/
cp -a "$copy_root/build/frobenius-reference/." build/frobenius-reference/
ln -s "$copy_root/.deps/lukehutch-SAT-benchmarks" .deps/lukehutch-SAT-benchmarks
python3 tools/bench/frobenius.py prepare
~~~

`prepare` prüft die 94 Eingaben anhand des versionierten Manifests. Fehlt der Upstream-Checkout, an seiner Stelle das öffentliche Repository mit dem festgelegten Commit beschaffen. Falls die Intel-Binärdateien fehlen oder wegen der Laufzeitbibliotheken nicht starten, den passenden Quellstand neu bauen und als Neubau ausweisen. Der Vergleich identischer Binärdateien bleibt in diesem Fall offen. Die Ryzen-Ausgangsmessung mit reproduzierbaren lokalen Builds kann trotzdem erfolgen. [Eingabemanifest](benchmarks/frobenius/manifest.json) · [Upstream am festgelegten Commit](https://github.com/lukehutch/SAT-benchmarks/tree/96b57c7b7e3ed8261f5b647f6253edf97d0c2528)

## M34 · Hardware und Neubau vor der ersten Solveränderung messen

1. **Übertragene Binärdateien.** Den SHA-Schnelltest unten zuerst mit den kopierten, geprüften Dateien ausführen. Nach einem kurzen Smoke-Test auch die 12-Bit-CNF im direkten Paar mit 60 s messen. Jeweils mit der korrespondierenden Intel-Zeile pro Solver vergleichen. Ein allgemeiner Umrechnungsfaktor für alle Solver wäre hier irreführend.
2. **Frischer Build.** Im neuen Worktree die fixierten Abhängigkeiten und beide CMake-Presets bauen. Vorhandene CMake-Caches aus der Kopie können absolute Intel-Pfade enthalten. Compiler, effektive Flags aus `compile_commands.json`, Quellrevision und Binärhash sichern. Den unveränderten lokalen Release vor weiteren Builds unter `build/ryzen7600-baseline/hybrid-sat` einfrieren. Dieselben Schnelltests mit diesem Build wiederholen. Für alle folgenden Entwicklungsvergleiche genau diese Ryzen-Baseline verwenden.
3. **Kissat korrekt zuordnen.** Mitkopiertes Kissat 4.0.4 dient als fester Anker. Für einen zusätzlich nativ gebauten Vergleich auch Kissat 4.0.4 mit dokumentierter Toolchain bauen und hashen. Der aktuelle Läufer erkennt Kissat an einem festen Pfad und prüft den Hash des alten Manifests. Ein beliebiger ausführbarer Pfad wird als Hybrid behandelt. Für einen zweiten Kissat-Build dem Läufer bei Bedarf eine explizite Backendrolle und ein Ryzen-Artefaktmanifest geben. Den separaten Hash des Ankers beibehalten. `mixed` braucht zusätzlich die Prüfer und den aktuellen Buildnachweis für `build/release/hybrid-sat`. [Läufer](tools/bench/frobenius.py) · [Build-Prüfungen](tools/bench/run.py) · [Buildanleitung](README.md)

Beispiele für dieselbe Bash-Sitzung. Vorher `SAT_CPU` auf den in M33 gewählten Kern setzen. Ausgabepfade pro Konfiguration und Quellstand eindeutig wählen.

~~~bash
: "${SAT_CPU:?SAT_CPU auf den gewählten logischen Kern setzen}"
out=results/ryzen7600
old='frozen build/frobenius-final/hybrid-sat --frobenius=adaptive'
ref='kissat kissat'
bench=(taskset -c "$SAT_CPU" python3 tools/bench/frobenius.py run)

"${bench[@]}" cnf "$out/copied-fast" 2 8 11 --cpu "$SAT_CPU" --timeout 10 --repetitions 3 --variant "$old" --variant "$ref"
"${bench[@]}" cnf "$out/copied-k12" 12 --cpu "$SAT_CPU" --timeout 60 --repetitions 3 --variant "$old" --variant "$ref"

python3 tools/build_deps.py --jobs 6
cmake --preset release && cmake --build --preset release && ctest --preset release
cmake --preset debug && cmake --build --preset debug && ctest --preset debug
mkdir -p build/ryzen7600-baseline
cp -a build/release/hybrid-sat build/release/candidate-build.json build/ryzen7600-baseline/
base='ryzen-base build/ryzen7600-baseline/hybrid-sat --frobenius=adaptive'
"${bench[@]}" cnf "$out/rebuilt-fast" 2 8 11 12 --cpu "$SAT_CPU" --timeout 60 --repetitions 3 --variant "$base" --variant "$ref"
"${bench[@]}" aig "$out/baseline-frontier-aig" 16 20 21 --cpu "$SAT_CPU" --timeout 10 --repetitions 1 --variant "$base"
"${bench[@]}" cnf "$out/baseline-frontier-cnf" 16 20 21 --cpu "$SAT_CPU" --timeout 10 --repetitions 1 --variant "$base"
"${bench[@]}" mixed "$out/baseline-mixed" --cpu "$SAT_CPU" --timeout 30 --repetitions 1 --variant "$base" --variant "$ref"
~~~

**Abnahme.** Hardwaredaten, beide Builds, alle verwendeten Eingabehashes, geprüfte Modelle/Beweise, Walltime mit und ohne Prüfung sowie Laufstreuung liegen vor. Bei großen Abweichungen zwischen den beiden Builds zuerst Flags, Binärrolle, tatsächlich gewählten Kernel und Drosselung untersuchen. Die volle 300-s-Baseline einschließlich Kissat einmal erheben, spätestens vor der Abschlusswertung. Entwicklungsrunden nutzen die kurzen Läufe.

## Versuchsregeln für M35–M41

- Für jede Hypothese einen einzeln abschaltbaren Schalter oder Diagnosemodus vorsehen. Immer den Kandidaten mit und ohne Änderung sowie gegen die eingefrorene Ryzen-Baseline prüfen. Für CNF-Vorteile gegenüber Kissat in derselben Sitzung beide Solver mit identischen Bytes messen. Bei AIG ist der direkte Referenzwert eine AIG-Zeit. Bei einem AIG-Vergleich mit Kissat die Konvertierung einrechnen.
- Als Entwicklungsdaten öffentliche 8/12/16/20/21/22/24-Bit-Fälle, passende gemischte Instanzen sowie frische Fälle mit wechselnden Nachrichten, freien Bitpositionen und frühen, mittleren und späten Treffern verwenden. Den bestehenden AIG-Generator vor der Wahl der Schwellen um einen separaten Satz **neuer** zurückgehaltener Seeds ab 21 Bit ergänzen. Für die CNF-Spur dieselben Aufgaben deterministisch kodieren, die Zuordnung der freien Bits zu DIMACS-Variablen mitführen und zusätzlich Kontrollvarianten mit permutierten IDs einfrieren. Die bestehenden Manifestdateien beibehalten. Alte M21–M32-Kontrollen sind Regressionstests. Die öffentlich bekannte Nonce, Dateinamen und andere Repräsentationen derselben Aufgabe sind keine Solver-Eingaben. [Generator](tools/bench/frobenius_fresh.py) · [Bestehende Kontrollen](benchmarks/frobenius/fresh.json)
- Ein Pilot kostet typischerweise 10 s je Lauf und etwa fünf Kernminuten je Variante. Für die Entscheidung mindestens drei abwechselnde Paare, bei knappen oder sehr kurzen Ergebnissen elf. Im schnellen Pilot mit 10 oder 60 s Limit sind ausschließlich die dort tatsächlich erreichten Timeout-Schranken zulässig. Fehlerhafte Modelle, Beweise oder voneinander abweichende Kernelresultate zuerst als Korrektheitsfehler bearbeiten. Bei vollständigem Pilotbudget und verfehltem Ziel den Befund dokumentieren und mit der nächsten unabhängigen Hypothese fortfahren.

## M35 · Die 20-Bit-Grenze vom Zeitbudget trennen

Den adaptiven Suchpfad mit einem konfigurierbaren maximalen freien Support versehen. Zunächst auf 21–24 Bit erweitern, das bestehende adaptive Budget von 200–900 ms und AVX2 beibehalten. Sowohl AIG als auch die aus CNF rekonstruierte Schaltung müssen die Option erhalten. Pro Instanz freien Support, tatsächlichen Abbruchgrund, geprüfte Belegungen, Zeit im Kernel und Zeit im anschließenden CDCL protokollieren. Randfälle bei null freien Bits, Reststapeln, Annahmen und großen Schiebezahlen prüfen. Den Suchraum nur stückweise materialisieren. [Suchgrenze](src/circuit/packed.cpp) · [CNF-Einstieg](src/circuit/recover.cpp)

**Entscheidung.** Bei 21 und 22 Bit nachweisen, dass der Kernel tatsächlich arbeitet. Auf mindestens einem zuvor offenen öffentlichen oder frischen Fall einen geprüften Treffer innerhalb von 10 s anstreben. Endet die Suche nun am Zeitbudget, ist das ein konkreter Messwert für M36.

## M36 · Ein-Kern-Suchbudget anhand des Durchsatzes vergeben

Maximalen Support und AVX2 aus M35 festhalten. In einer Ablation das bisherige Budget gegen beispielsweise 2, 5 und 15 s testen, jeweils mit ausreichend höherem **identischem äußerem Solverlimit**. Die ersten verarbeiteten Stapel für eine Kostenschätzung verwenden, ihren Fortschritt behalten. Formeln mit starker Abdeckung und engem Eingabesupport gegen partielle und unstrukturierte CNFs testen. Die Prognose an festen Arbeitsintervallen und verteilt liegenden Zeugen prüfen. Budgetablauf führt zum vollständigen Solver. Eine erschöpfte Teilsuche allein begründet kein UNSAT.

**Entscheidung.** Ziel sind mindestens zwei zusätzliche verifizierte Größen gegenüber der Desktop-Baseline oder ≥25 % weniger PAR-2 auf dem vorab festgelegten Grenzbereich. Auf Kontrollen höchstens 5 % höherer PAR-2 bei mindestens gleicher Abdeckung. Kosten sinnlos verbrauchter Suchzeit ausdrücklich mitrechnen.

## M37 · Einen portablen AVX-512-Direktvergleich implementieren

Im bestehenden Acht-Wort-Block verarbeitet AVX2 die gleichen 512 Belegungen in zwei 256-Bit-Hälften. Einen AVX512F-Kern mit einem ZMM-Register pro Block ergänzen. Zuerst dieselben Operationen, Datenstrukturen, Reihenfolge, Gruppierung und Blockbreite wie AVX2 verwenden. Neue Varianten für AVX2 und AVX‑512 auch auf dem CNF-Recovery-Pfad erzwingbar machen, der heute den Kernel intern auswählt. Diagnostik erfasst angeforderten und tatsächlich ausgeführten Kernel. Die folgenden Schalternamen sind Vorschläge zur Implementierung, etwa `--packed-kernel=avx512` und `avx512-grouped`. [Bestehender Kern](src/circuit/packed.cpp) · [Optionen und Aufruf](src/main.cpp)

Den AVX‑512-Code mit funktionslokalem Target oder eigener Übersetzungseinheit kompilieren. Zur Laufzeit CPU- und OS-Unterstützung für alle benutzten Erweiterungen einschließlich ZMM-/Maskenzustand sicherstellen, bevor der Kern aufgerufen wird. Generischen Startpfad, AVX2 und skalaren Rückweg erhalten. Ein Diagnosemodus mit erzwungener, fehlender ISA muss dies sichtbar machen. Ein globales `-march=native` würde diesen Vergleich und die Portabilität des Binaries verfälschen.

**Abnahme.** Exhaustive kleine DAGs, invertierte Gatter, Konstanten, MUX, unvollständige Restgruppen, exakte Budgetgrenzen und Rückübersetzung von Treffern gegen den portablen Kernel prüfen. Identische Ausgabebits für exakt dieselben Intervalle verlangen. Maschinencode auf die beabsichtigten YMM/ZMM-Instruktionen prüfen und automatischen Fallback mindestens mit deaktivierter AVX‑512-Auswahl testen. Später dasselbe portable Binary auf Intel gegenprüfen, sofern verfügbar.

## M38 · AVX2, AVX-512 und ternäre Logik auf Zen 4 messen

Zuerst **feste Belegungsintervalle** auf öffentlichen und frischen 16–24-Bit-Netzen auswerten, unabhängig von Trefferlage und adaptiver Uhr. Prüfsumme oder identische Treffermasken erfassen. Jeweils gruppiert gegen gruppiert, ungruppiert gegen ungruppiert messen. Dann genau eine weitere Variante hinzufügen, die passende Auswahl- oder kombinierte Boolesche Operationen mit `VPTERNLOG` auswertet. Falls `AVX512VL` verfügbar ist, eine 256-Bit-EVEX-Variante als Kontrolle für den Instruktionsvorteil gegenüber der reinen Registerbreite messen. Wahrheitswerte und Operandreihenfolge für jedes verwendete Muster exhaustiv testen.

Belegungen/s, ns/Belegung, Aufbauzeit, Suchzeit, verifizierte CLI-Zeit und RSS erfassen. Wenn zugänglich, zusätzlich Takt, Zyklen, Instruktionen und Cache-Misses mit `perf stat` in separaten Diagnoseläufen messen. Zu jeder Variante die Laufreihenfolge rotieren. Den Gewinner mit normaler Zeugenprüfung und identischer Budgetpolitik auch bei 12, 20, 21 und 24 Bit messen.

**Entscheidung.** AVX‑512 für einen Bereich automatisch wählen, wenn auf mindestens zwei frischen Fällen dort ≥15 % mehr Kern-Durchsatz **und** ≥10 % weniger Ende-zu-Ende-Solverzeit oder ein zusätzlich bestätigter Fall entstehen, ohne relevante Kontrollregression. Unterhalb der Schwelle explizit wählbar belassen oder verwerfen. Einen reinen Mikrokernelgewinn mit seinem Anteil an der Gesamtlaufzeit berichten.

## M39 · Die feste Aufbauzeit kleiner CNFs senken

Für 2, 8, 12 und 16 Bit die Zeit für Parse, Klauselindex, Mustererkennung, Orientierung, topologische Ordnung, Bedeckungsprüfung, Modellerweiterung und Prüfung auflösen. Den teuersten gemessenen Teil angehen. Erste Hypothesen sind mehrfacher Durchlauf über dieselben Klauseln und temporäre Allokationen. Einen wiederverwendbaren kompakten Index bzw. reservierten Speicher jeweils einzeln testen. Die gesamte Modellprüfung auf den Originalklauseln erhalten. Kontrollen sind permutierte IDs, gemischte Klauselreihenfolge, widersprüchliche Restklauseln und gewöhnliche CNFs ohne verwertbare Schaltung. [Erkennung](src/circuit/recover.cpp) · [Erkannte Definitionen im 12-Bit-Fall](benchmarks/frobenius/m26.md)

**Entscheidung.** Bei gleicher Kernelwahl ≥25 % weniger kalte Gesamtzeit bei 8 und 12 Bit, bestätigt auf wenigstens zwei frischen Eingaben. Vorteil gegenüber Kissat und Restabstand zu beiden Frobenius-Ständen erneut berechnen. Einen Gewinn aus geändertem Messumfang ausschließen.

## M40 · Bei hohen Bitbreiten den verbleibenden Engpass angehen

Auf dem besten Stand zuerst 21–24 Bit messen. Dann mit geometrisch steigenden Bitbreiten bis 32 fortschreiten, solange das vorab gesetzte Zeitbudget aussagekräftige Läufe erlaubt. Bei überwiegend speichergebundenem Kernel gruppierte Auswertung mit lokaleren Operanden und kürzeren Lebenszeiten gegen dieselbe Gatterfolge testen. Bei überwiegenden Booleschen Operationen eine kleine, häufige Gatterkombination im Auswertungsplan fusionieren und mit ungeänderter Speicherbelegung vergleichen. Frühere M23-/M27-Versuche als Kontrollen verwenden. Die alte Worterkennung fand im öffentlichen SHA-Netz keine verwertbare Wortgruppe. Vor einer erneuten Wortoptimierung zunächst reale Musterabdeckung belegen. [M23](benchmarks/frobenius/m23.md) · [M27](benchmarks/frobenius/m27.md)

**Entscheidung.** Zusätzliche verifizierte Bitbreite innerhalb desselben Zeitlimits oder ≥20 % mehr Durchsatz mit sinkender Gesamtzeit auf frischen großen Netzen. Eine Laufzeitschätzung für 32 Bit als Schätzung kennzeichnen. Einen Erfolg für 32 Bit erst nach verifiziertem Lauf zählen.

## M41 · Auswahl einfrieren und die gemischte Leistung schützen

Aus Aufbaukosten, freiem Support und gemessenem Durchsatz einen einfachen Auswahlpunkt zwischen portablem, AVX2- und AVX‑512-Kern sowie CDCL-Fallback ableiten. Erst auf Entwicklungseingaben einstellen, dann Commit und Profil **vor** dem Öffnen der neuen Holdouts einfrieren. Die 30 gemischten CNFs auf die 29 auf Intel gelösten Instanzen, insbesondere XOR- und Multipliziererbeweise, und mögliche Gewinne beim offenen SHA-UNSAT-Fall prüfen. Als Hauptreferenz gilt die tatsächlich erzielte Ryzen-Baseline. Jede Änderung einzeln abschalten können. [Vorherige Selektorentscheidung](benchmarks/frobenius/m32.md)

**Entscheidung.** Gleiche oder bessere verifizierte Abdeckung auf den Desktop-Kontrollen bei höchstens 5 % höherer PAR-2-Summe. Ziel sind ≥24/32 geprüfte öffentliche SHA-CNFs und ein bestätigter Gewinn auf den neuen Holdouts. Ein spezialisierter Vorteil bleibt als benanntes Profil ausweisbar.

## M42 · Abschlussreihe und Übergabe

Für die Abschlussläufe einen neuen Ergebnisordner verwenden. Im folgenden Beispiel bezeichnet `candidate` das gebaute und eingefrorene Release unter `build/release`. Vor dem Lauf Buildhash festhalten und bis zum Export keine weiteren Builds dorthin schreiben. Das eingefrorene Desktop-Baselineprofil aus M34 für die vollständigen CNF- und AIG-Reihen mitführen, wie unten gezeigt. Liegen protokollgleiche vollständige Desktop-Baselines bereits vor, diese beim Bericht einlesen und die entsprechende Variante im Aufruf weglassen.

~~~bash
winner='ryzen-final candidate --frobenius=adaptive'
"${bench[@]}" cnf "$out/final-cnf" --cpu "$SAT_CPU" --timeout 300 --repetitions 1 --stop 3 --variant "$base" --variant "$winner" --variant "$ref"
"${bench[@]}" aig "$out/final-aig" --cpu "$SAT_CPU" --timeout 300 --repetitions 1 --stop 3 --variant "$base" --variant "$winner"
"${bench[@]}" mixed "$out/final-mixed" --cpu "$SAT_CPU" --timeout 30 --repetitions 1 --variant "$winner" --variant "$ref"
python3 tools/bench/frobenius.py export "$out/final-trials.csv" "$out/final-cnf" "$out/final-aig" "$out/final-mixed"
~~~

- Drei aufeinanderfolgende Timeouts beenden die jeweilige SHA-Reihe. Höhere Fälle als ausgelassen ausweisen. Bei 300 s ergeben Timeouts und regelbedingt ausgelassene Fälle 600 s PAR-2. Auf der gemischten Suite sind es 60 s. SAT-Modelle gegen ursprüngliche CNF oder AIG sowie für SHA den Digest prüfen. UNSAT mit unabhängiger Zertifikatsprüfung bestätigen. Verifikationszeit und Solverzeit getrennt und zusammen angeben.
- Pro gemeinsam verifiziertem CNF-Fall gilt `S = t(Kissat 7600) / t(Hybrid 7600)`. Den geschätzten Restabstand als `(t(Kissat Autor) / t(Frobenius Autor)) / S` nur für passende gemessene Werte angeben. Tweet-Version und aktualisierte Version am jeweiligen Commit benennen. Bei Timeouts nur belegte Schranken und bei ausgelassenen Fällen keine Einzelzeit ausweisen. Für AIG die direkt gemessenen AIG-Zeiten mit Hardwareangabe gegenüberstellen. [Tweet-Stand](https://github.com/lukehutch/SAT-benchmarks/blob/3206f869d2c591ee3630535b2dc797ea13150475/sha256-64r-nonce-scaling/README.md) · [Späterer Vergleichsstand](https://github.com/lukehutch/SAT-benchmarks/blob/96b57c7b7e3ed8261f5b647f6253edf97d0c2528/sha256-64r-nonce-scaling/README.md)
- Einen versionierten Ryzen-Bericht mit Einzelzeiten, Siegen und Nenner, Median gepaarter Faktoren, Abdeckung und PAR-2 pro Suite erstellen. Drei Effekte ausdrücklich beziffern: identisches Binary auf Intel und Ryzen, alter und neuer Solver auf Ryzen, AVX2 und AVX‑512 im selben Ryzen-Build. Unterschiede zwischen alten und neuen Builds auf Intel nur aus dort tatsächlich ausgeführten Messungen ableiten. Der bisherige Berichtsgenerator enthält feste Intel-Angaben und M26-Referenzwerte. Für den Desktop Host und Referenzläufe explizit parametrisieren oder einen separaten Ryzen-Bericht aus den eigenen CSV-Daten erzeugen. [Bisheriger Berichtsgenerator](tools/bench/frobenius_summary.py)
- Je Meilenstein Quellstand, Binärhash, vollständigen Befehl, Auswahlentscheidung und bekannte Einschränkungen im Repo ablegen. Rohlogs, Prüferausgaben und resumierbare Laufdaten bleiben unter `results/ryzen7600/`. Zum Abschluss Release- und Sanitizer-Tests ausführen und eine kurze Reproduktionsanleitung vom frischen Checkout bis zur kleinen Ergebnistabelle beilegen. Damit erhält der Nutzer die Grundlage für eine spätere öffentliche Aussage.
