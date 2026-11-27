# Ryzen 5 7600 · Messprotokoll

## M33 · Messplatz

Der übertragene Checkout steht auf `b6a380c46846353855e6857c7ba9d81a47a134ae`. Der separate Worktree auf `perf/ryzen-7600` liegt unter `build/ryzen7600-worktree` im Transferordner. Seine Build-Caches und Ergebnisse liegen innerhalb dieses Worktrees. Die historischen Intel-Referenzen liegen im Transferordner.

Der Host weist einen AMD Ryzen 5 7600 mit sechs physischen Kernen, zwölf logischen CPUs, 30 GiB nutzbarem RAM und Mikrocode `0xa60120c` aus. Linux `7.2.9-1-MANJARO` stellt im Container die CPUs 0–11 und die Flags `avx2`, `avx512f` und `avx512vl` bereit. `taskset -c 5` ist zulässig. CPU 11 ist der SMT-Geschwisterthread von CPU 5. Die parallelen GPU-Messungen halten laut Nutzer beide CPUs frei. Die gepaarten Solver- und Prüferläufe verwenden CPU 5. Die CPU-Temperatur, die von sysfs gemeldete Frequenz und die Auslastung des Geschwisterthreads werden separat aufgezeichnet. Boost war aktiv. Der Treiber meldete `amd-pstate-epp`, Governor `powersave` und EPP `balance_performance`. Der PBO-Status ist unbekannt.

| Artefakt | SHA-256 |
|---|---|
| `build/frobenius-final/hybrid-sat` | `416aad3d9e958380e080e061d6beba9ec38173a08799514a6c519ad357e1f89d` |
| `build/frobenius-reference/hybrid-sat` | `e2cfbc1d4b2e2a81a950196f44bc9dc9c1e771e900285396ed4ec4e234dfc0d6` |
| `build/frobenius-reference/kissat` 4.0.4 | `e658ce25335648bf48f86cea7bedea27652c1182f2409b882204e0de2f96111a` |
| `benchmarks/frobenius/manifest.json` | `af030b6838aa6f99d99f36db11981c8f0c0aad4b3dc59553b68eac4dd4d268cc` |

Alle drei Binärdateien haben Ausführungsrechte. Der Hash des Intel-Endbuilds stimmt mit der veröffentlichten Referenz überein. Sein Buildnachweis nennt den damaligen Git-HEAD `425976c`. Die erfassten Quelldatei-Hashes entsprechen vollständig dem gemessenen Quellstand `52583cd` und auch dem Transfer-HEAD `b6a380c`.

Der verlinkte Benchmark-Checkout enthält Commit `96b57c7b7e3ed8261f5b647f6253edf97d0c2528`. `python3 tools/bench/frobenius.py prepare` hat alle 94 Eingaben entpackt. Ein unabhängiger Durchlauf hat alle 94 SHA-256-Werte gegen das Manifest geprüft. Die Eingaben liegen unter `results/frobenius-m21-m32/inputs/` im Ryzen-Worktree. Das vollständige Systemprotokoll liegt unter `results/ryzen7600/m33-environment.txt`.

## M34 · Übertragene Binärdateien

Der Warmlauf nutzte die öffentliche 2-Bit-CNF mit beiden Solvern. Danach liefen je drei abwechselnde Paare für 2, 8 und 11 Bit bei 10 s Limit und für 12 Bit bei 60 s Limit. Jeder Solverstart war ein eigener Prozess. Alle 24 Messläufe und beide Warmläufe lieferten ein geprüftes DIMACS-Modell und den erwarteten SHA-256-Digest. Die Tabelle enthält den Median in Sekunden, bei der Solverzeit zusätzlich Minimum und Maximum. Die Gesamtdauer ist der Median der pro Versuch addierten Solver- und Prüfdauer.

| Bits | Binärdatei | Solver, s (min–max) | Prüfung, s | Gesamt, s | Intel-Solver, s |
|---:|---|---:|---:|---:|---:|
| 2 | Hybrid | 0,118 (0,118–0,118) | 0,441 | 0,559 | 0,267 |
| 2 | Kissat | 0,047 (0,043–0,055) | 0,440 | 0,487 | 0,101 |
| 8 | Hybrid | 0,120 (0,120–0,122) | 0,448 | 0,570 | 0,271 |
| 8 | Kissat | 0,790 (0,740–0,826) | 0,455 | 1,248 | 1,596 |
| 11 | Hybrid | 0,124 (0,122–0,126) | 0,452 | 0,576 | 0,275 |
| 11 | Kissat | 1,370 (1,254–1,522) | 0,449 | 1,820 | 2,076 |
| 12 | Hybrid | 0,121 (0,120–0,129) | 0,450 | 0,571 | 0,275 |
| 12 | Kissat | 18,533 (16,721–21,832) | 0,456 | 18,989 | 42,085 |

Die historischen Vergleichswerte stammen aus [den Intel-Einzelversuchen](final-trials.csv) und [dem 12-Bit-Kissat-Lauf](m26-trials.csv). Eingabe- und Binärhashes stimmen überein. Für 12 Bit ist dasselbe Hybrid-Binary auf dem Ryzen etwa 2,28-mal so schnell wie auf dem Intel-Rechner. Bei Kissat beträgt der Faktor 2,27. Der 12-Bit-Vorteil von Hybrid gegenüber Kissat ist auf beiden Rechnern ähnlich, jeweils rund 153–154× bei der Solverzeit. Einschließlich unabhängiger Prüfung beträgt er beim Ryzen rund 33×.

CPU 11 war während des protokollierten Zeitfensters zu 0,47 % ausgelastet. Die Stichproben meldeten für CPU 5 rund 5,145–5,150 GHz und für die CPU 62,4–73,9 °C Tctl. Einzelzeiten, Diagnosezeilen, Rohmodelle und Prüferausgaben stehen in `results/ryzen7600/copied-*`. Export und Telemetrie liegen unter `results/ryzen7600/m34-copied-trials.csv` und `results/ryzen7600/m34-copied-telemetry.csv`.

```bash
out=results/ryzen7600
old='frozen build/frobenius-final/hybrid-sat --frobenius=adaptive'
ref='kissat kissat'
bench=(taskset -c 5 python3 tools/bench/frobenius.py run)
"${bench[@]}" cnf "$out/copied-smoke" 2 --cpu 5 --timeout 10 --repetitions 1 --variant "$old" --variant "$ref"
"${bench[@]}" cnf "$out/copied-fast" 2 8 11 --cpu 5 --timeout 10 --repetitions 3 --variant "$old" --variant "$ref"
"${bench[@]}" cnf "$out/copied-k12" 12 --cpu 5 --timeout 60 --repetitions 3 --variant "$old" --variant "$ref"
```

## M34 · Lokaler Neubau

Der Neubau verwendet die festgelegten Commits aus `dependencies.lock.json`, GCC und G++ 16.2.1 aus `/usr/bin`, CMake 4.4.4, Ninja 1.13.2 und OpenSSL 3.6.5. Der andere standardmäßig im `PATH` sichtbare GCC ist Version 12.5.0. Die Builds nutzten zwei Aufträge auf den für dieses Projekt reservierten CPUs 5 und 11. Beim statischen CryptoMiniSat-Link fehlten die statischen Systembibliotheken. `--cms-dynamic` baut dessen gepinnten Quellstand mit den installierten GMP- und zlib-Bibliotheken. LeakSanitizer konnte in der Sandbox das CaDiCaL-Probeprogramm nicht ausführen. Beim Konfigurieren der Sanitizer-Abhängigkeit und beim Debug-Testlauf wurde deswegen `ASAN_OPTIONS=detect_leaks=0` gesetzt. Die Instrumentierung mit AddressSanitizer und UndefinedBehaviorSanitizer blieb aktiv.

| Lokales Artefakt | SHA-256 |
|---|---|
| Release und eingefrorene Baseline | `7de7eeb821bad82cbb1356014cdedae1bbb9656b2f9c7ce8e99ff2599476bccf` |
| Debug | `13cf647e16752b9d3cd0d41d4f53307464fc11ef56d9d91230accf92ad853d2a` |
| Nativ gebautes Kissat 4.0.4 | `beb3683634ff40b43be40ce35979d3f1883d6360d5cfcf1df98632985d26326b` |
| Release-`compile_commands.json` | `c9436ac80fbe32f879307594bfe4844799ea5c400d78b8d6cfb47b1bf07865f1` |
| Debug-`compile_commands.json` | `a4479bb39e9caf23c5c7f3b91e5861619cff8b56b56f15d9706b3ec3593d285a` |

Release und Debug bestanden beide 12 von 12 CTest-Zielen. Für die Messreihe dient weiterhin das übertragene Kissat als fester Anker. Der lokale Kissat-Build ist separat dokumentiert. `build/ryzen7600-baseline/` enthält den eingefrorenen Release mit Buildnachweis und Compilerbefehlen. Vollständige Protokolle liegen in `results/ryzen7600/m34-build.log` und `.deps/logs/`.

```bash
export PATH="/usr/bin:$PATH" CC=/usr/bin/gcc CXX=/usr/bin/g++
ASAN_OPTIONS=detect_leaks=0 taskset -c 5,11 python3 tools/build_deps.py --jobs 2 --cms-dynamic
taskset -c 5,11 cmake --preset release
taskset -c 5,11 cmake --build --preset release --parallel 2
taskset -c 5,11 ctest --preset release
taskset -c 5,11 cmake --preset debug -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
taskset -c 5,11 cmake --build --preset debug --parallel 2
ASAN_OPTIONS=detect_leaks=0 taskset -c 5,11 ctest --preset debug
```

### Neue SHA-Eingaben

Der Generator mit Rust 1.93.1 hat den historischen Satz bytegenau reproduziert. Der neue Entwicklungsdatensatz hat zwölf Aufgaben und der separate Holdout sechs Aufgaben ab 21 freien Bits. Jede Aufgabe hat drei Repräsentationen aus denselben SHA-Eingaben. Die CNF stammt aus dem eingefrorenen Hybrid-Encoder mit `--aiger --copt=off --expect 0=1 --compile-only`. Zur Kontrolle permutiert der Generator nur Variablen-IDs. Das jeweilige Manifest bindet die Prüfer an die DIMACS-IDs der freien Bits. Die Hashes wurden vor den Solverexperimenten eingefroren und durch eine zweite Generierung bestätigt. Die Holdouts werden erst mit dem eingefrorenen Profil gemessen.

| Manifest | SHA-256 |
|---|---|
| [Entwicklung](ryzen-fresh-development.json) | `c099b26e670e8547f000d41da6506889c527b8e550f841d20d2dc085cd972ba4` |
| [Holdout](ryzen-fresh-holdout.json) | `2d32d7538cf0a654eedc892b3bcd4282d06d5e3db3316479ad89108535e4652f` |

```bash
python3 tools/bench/frobenius_fresh.py --rustc /path/to/rustc-1.93.1 --ryzen development
python3 tools/bench/frobenius_fresh.py --rustc /path/to/rustc-1.93.1 --ryzen holdout
```

Die Kurzreihe des lokalen Releases wiederholte die Paarung mit dem übertragenen Kissat. Alle 24 Modelle und Digests wurden geprüft. In der gemischten Suite waren zusätzlich die Originalbeweise für sämtliche als UNSAT gezählten Lösungen geprüft.

| Messung | Ryzen-Baseline | Übertragenes Kissat |
|---|---:|---:|
| 2-Bit-CNF, Median Solverzeit | 0,111 s | 0,043 s |
| 8-Bit-CNF, Median Solverzeit | 0,112 s | 0,622 s |
| 11-Bit-CNF, Median Solverzeit | 0,114 s | 0,806 s |
| 12-Bit-CNF, Median Solverzeit | 0,113 s | 16,537 s |
| 12-Bit-CNF, Median mit Prüfung | 0,567 s | 16,990 s |
| Gemischt, verifiziert | 29/30 (19 SAT, 10 UNSAT) | 24/30 (16 SAT, 8 UNSAT) |
| Gemischt, PAR-2 bei 30 s | 66,959 s | 378,366 s |

Der Grenzpilot mit 10 s Limit verifizierte 16 und 20 Bit. Die Solverzeiten für AIG lagen bei 0,216 s und 0,341 s, für CNF bei 0,125 s und 0,243 s. Der 21-Bit-Fall erreichte in beiden Formaten das Limit. Im AIG-Protokoll steht `stop=free_inputs`, im CNF-Protokoll sind bei 21 Eingängen null Batches erfasst. Die einzige offene gemischte Instanz der Ryzen-Baseline war `sha256_64r_k16_unsat`. Alle 90 Ergebnisse, Eingabehashes, Verifikationszeiten und Diagnosen sind in `results/ryzen7600/m34-baseline-trials.csv` exportiert. Das Ausführungsskript liegt unter `results/ryzen7600/run-m34-baseline.sh`.

Während der Baseline endeten die parallelen GPU-Messungen laut Nutzermeldung. Der genaue Meldungszeitpunkt steht in `results/ryzen7600/host-changes.txt`. Die schnellere Kissat-Zeit im zweiten Lauf ist ein beobachteter Unterschied der Messfenster. Deshalb wurde zusätzlich ein direkt wechselnder Vergleich der beiden Hybrid-Binärdateien auf CPU 5 angesetzt. Die weiteren Builds nutzen sechs physische Kerne.

Der direkte Vergleich nach Ende der GPU-Messungen verwendete je elf Paare für 8 und 12 Bit. Alle 44 Modelle waren verifiziert. Der lokale Release gewann bei der Solverzeit 11 von 11 Paaren pro Fall, mit einem Medianfaktor von 1,076× bei 8 Bit und 1,080× bei 12 Bit. Bei 12 Bit betrugen die Mediane 0,112 s und 0,120 s sowie einschließlich Prüfung 0,565 s und 0,574 s. Die Wiederholung verwendete beide Binärdateien mit `--frobenius=adaptive`, CPU 5 und einem Limit von 10 s. Einzelwerte stehen in `results/ryzen7600/m34-same-session.csv`.

Große unvollständige Beweise aus Timeouts sind als `proof.*.zst` archiviert. Die dekomprimierten Bytes wurden gegen den SHA-256-Wert im Laufprotokoll geprüft. Die Archive und ihre Prüfsummen stehen in `results/ryzen7600/m34-timeout-proof-archives.txt`. Der vollständige 300-s-Vergleich der Ryzen-Baseline ist in der Abschlussreihe vorgesehen.

## M35 · Grenze des freien Supports

Der Schalter `--packed-max-free=N` wirkt im adaptiven Frobenius-Suchpfad für AIG und rekonstruierte CNF. Der Standardwert beträgt 20. M35 testet 24 mit dem bisherigen adaptiven Budget von 200–900 ms und der bisherigen AVX2-Auswahl. Der Kernel materialisiert weiterhin einzelne Stapel. Beide Eingabewege protokollieren tatsächlich freie Eingänge, Stapel, Belegungen, Zeit im Kernel und Abbruchgrund. Bei anschließendem CDCL ist dessen Beginn verfügbar. Ein vollständig beendeter Backend-Aufruf protokolliert seine Zeit separat. Bei Timeout bleibt das äußere Limit die belastbare Schranke.

| Repräsentation und Fall | Baseline und 20-Bit-Kontrolle | Grenze 24, Median der Solverzeit |
|---|---|---|
| AIG öffentlich, 21 Bit | je 0/3 in 10 s | 3/3, 0,632 s |
| CNF öffentlich, 21 Bit | je 0/3 in 10 s | 3/3, 0,518 s |
| AIG frisch, 21 Bit, früher Treffer | je 0/3 in 10 s | 3/3, 0,334 s |
| AIG frisch, 22 Bit, früher Treffer | je 0/3 in 10 s | 3/3, 0,400 s |
| AIG und CNF öffentlich, 22 und 24 Bit | je 0/3 in 10 s | je 0/3, Abbruch des Kernels bei 900 ms |

Der Kernel verarbeitete beim öffentlichen 22-Bit-Fall jeweils rund 2,9 Millionen AIG-Belegungen bzw. 3,1 Millionen CNF-Belegungen vor dem Zeitlimit. Die Vollraumprognosen lagen bei rund 1,36 s und 1,44 s. Bei 24 Bit lagen sie bei 5,50 s und 5,88 s. Die öffentlichen Kontrollen bei 8, 12, 16 und 20 Bit wurden in allen Varianten und Läufen verifiziert. Ihre Mediane lagen nahe an der Baseline, etwa 0,246 s gegenüber 0,246 s bei 20-Bit-CNF. Die zuerst verwendeten frischen, aus AIG expandierten CNFs haben rund 188.000 Variablen und überschreiten die 150.000-Variablen-Grenze von `recover_definitions`. Bei jeweils 0/3 Treffern lösten sie keinen gepackten Suchlauf aus. Der neue direkte DIMACS-Export behält für nachfolgende Versuche die kompakteren Upstream-Gatterklauseln.

Die 171 Versuche, Diagnosefelder und Prüfergebnisse stehen in `results/ryzen7600/m35-trials.csv`. Rohdaten und exakte Aufrufe liegen in `m35-aig/`, `m35-cnf/`, `m35-fresh/` und `run-m35.sh` unter demselben Verzeichnis. Der gemessene Binärhash ist `261643ab4e9b525fe193c701fea9f9fbb5297ac083757d27ddccc52b62ddf1c2`. Der Quellpatch gegen `b6a380c` liegt als `m35-source.patch` mit SHA-256 `60eb4469d2a4e2688c0f0e57ed7e5e8a57e2e5b8bcfa3063245cae0c3ab8c35e` vor. Release- und ASan/UBSan-Schaltungstests bestanden einschließlich Null-Support, Reststapeln, Annahmen und Bereichsfehlern.

Für M36 wird 24 als experimentelle Supportgrenze beibehalten. Bei 22 und 24 Bit ist das Zeitbudget der gemessene Engpass.

### Kompakte CNF-Kontrollen

Vor der M36-Abstimmung wurde für dieselben Entwicklungs- und Holdout-Aufgaben zusätzlich direktes DIMACS aus dem Upstream-Generator erzeugt. Der Export erhält die kompakten XOR-, Mehrheits- und Auswahlklauseln. Die Rust-Seite prüft vor dem Export, dass die freien Eingänge aktiv sind und am Anfang der Variablenreihenfolge stehen. Der Fall mit 21 freien Bits und frühem Treffer hat als direktes DIMACS 44.375 Variablen und 286.452 Klauseln. Beide Manifeste sind reproduzierbar eingefroren.

| Manifest | SHA-256 |
|---|---|
| [Direktes DIMACS, Entwicklung](ryzen-fresh-direct-development.json) | `dc7d26aff15afd48597ea8dbc37cc4f40b8346523dcd84da60a6a61499cec096` |
| [Direktes DIMACS, Holdout](ryzen-fresh-direct-holdout.json) | `f4c049abd446c85f10a14579d3a110357e2044c0b39ecce4c3fd86677ac580c0` |

`python3 tools/bench/frobenius_fresh.py --rustc /path/to/rustc-1.93.1 --ryzen development --cnf-layout direct` reproduziert die direkten Entwicklungseingaben. Für die unabhängige Holdout-Partition ist `--ryzen holdout` zu verwenden.

## M36 · Durchsatz und Suchbudget

Die Ablation hält den maximalen freien Support bei 24 und verwendet AVX2 mit der bestehenden Gruppierungsauswahl. `--packed-budget-ms=N` setzt eine Obergrenze. Nach den ersten 32 Wortstapeln schätzt der Kernel die Dauer aus der bereits ausgeführten Arbeit. Die Stapel zählen zum laufenden Versuch. Das äußere Limit beträgt für sämtliche Varianten 18 s. Die 27 Grenzversuche pro Variante umfassen öffentliche AIGs und CNFs bei 21, 22 und 24 Bit sowie drei neue Fälle mit verteilter Trefferlage.

| Variante | Grenzversuche verifiziert | PAR-2 Grenze, s | Kontrollen verifiziert | PAR-2 Kontrollen, s |
|---|---:|---:|---:|---:|
| Eingefrorene Baseline | 0/27 | 972,000 | 21/21 | 4,167 |
| 900 ms | 12/27 | 547,880 | 21/21 | 4,104 |
| 2.000 ms | 24/27 | 131,151 | 21/21 | 4,109 |
| 5.000 ms | 27/27 | 38,080 | 21/21 | 4,103 |
| 15.000 ms | 27/27 | 38,047 | 21/21 | 4,111 |

Bei 5 s lag die öffentliche AIG-Solverzeit im Median bei 0,623 s, 1,342 s und 1,354 s für 21, 22 und 24 Bit. Für CNF betrug sie 0,526 s, 1,175 s und 1,189 s. Der späte frische 24-Bit-AIG war bei 2 s in allen drei Paaren offen und wurde bei 5 s in allen drei Paaren verifiziert. Der Median betrug 5,012 s einschließlich Vorbereitung. Für denselben Fall lag die anfängliche Vollraumprognose in einem Lauf bei 5,04 s. Die auf Basis der gesamten bis zum Treffer geleisteten Arbeit berechnete Vollraumzeit betrug 4,79 s. Die Stichproben aus den ersten Stapeln lagen bei den neun Grenzfällen in Wiederholung 0 rund 4–24 % über der jeweiligen aus dem gesamten Suchlauf hochgerechneten Kernzeit.

Die Teilstrukturkontrolle ergänzt die öffentliche 8-Bit-CNF um 19.432 Klauseln auf neuen, disjunkten Variablen. Mit 277.592 von 297.024 gedeckten Klauseln (93,46 %) protokollierte der gepackte Pfad `stop=coverage` und null Belegungen. Der vollständige Solver lieferte ein verifiziertes Modell. Die unstrukturierten Kontrollen lieferten geprüfte UNSAT-Beweise. Der Abruf der Beweise sowie die Modellprüfung sind in den Rohdaten getrennt erfasst.

Für die weiteren Versuche wird die 5-s-Obergrenze gewählt. Sie senkt die PAR-2-Summe im Grenzbereich um rund 93 % gegenüber 900 ms bei gleicher Supportgrenze. Die 15-s-Variante hat dieselbe Abdeckung und eine praktisch identische Grenz-PAR-2-Summe. Alle 240 Versuche stehen in `results/ryzen7600/m36-trials.csv`. Das Skript `run-m36.sh` definiert die Varianten und `m36-make-partial.py` die Teilstrukturkontrolle. Der Binärhash lautet `aab67822601d322b74d1bef7f9435b9d3b5e619c619b4d207b7932412acb0b3a`. Der Quellpatch gegen `b6a380c` hat SHA-256 `ecb940c49ad740ff00e7cf27c74effedd8990221c0976cbe58eac4a06d7926b4`. Die Schaltungs- und Policy-Tests bestanden in Release und ASan/UBSan.

## M37 · Direkter AVX-512-Kern

`--packed-kernel=avx512` und `avx512-grouped` verarbeiten dieselben 512 Belegungen pro Stapel wie AVX2. Die Eingabe-, Gatter- und Belegungsreihenfolge ist innerhalb der jeweiligen Gruppierungsvariante gleich. Die ZMM-Funktionen haben lokale ISA-Targets. Der Aufruf prüft AVX512F und die XCR0-Bits für XMM-, YMM-, Masken- und ZMM-Zustand. Die Diagnose erfasst den angeforderten und ausgeführten Kernel. Die erzwungene Auswahl gilt auch für den großen CNF-Recovery-Pfad. Mit `--packed-disable-avx512` ist der Wechsel zum passenden portablen Kernel reproduzierbar.

Der Schaltungstest prüft sämtliche 1.024 Belegungen eines Netzes mit AND, XOR, Auswahlgattern und invertierten Signalen gegen einen unabhängigen Evaluator. Er prüft zusätzlich nicht ausgerichtete Teilintervalle, Restgruppen, ein konstantes Netz, ungültige Bereiche, Modellrückübersetzung und den portablen Rückweg in AIG und CNF. Die Schaltungs- und Policy-Tests bestanden in Release und ASan/UBSan. `objdump` zeigt in der AVX2-Funktion YMM-Aufrufe sowie in der AVX512F-Funktion ZMM-Instruktionen. Die AVX512F-Direktvariante enthält null `vpternlog`-Instruktionen. Die Maschinencode-Auszüge liegen in `results/ryzen7600/m37-disassembly.txt`.

| Öffentlicher AIG | Portabel gruppiert | AVX2 gruppiert | AVX512F gruppiert |
|---|---:|---:|---:|
| 21 Bit | 2,12 Mio./s | 3,60 Mio./s | 3,71 Mio./s |
| 22 Bit | 2,11 Mio./s | 3,17 Mio./s | 3,24 Mio./s |
| 24 Bit | 2,12 Mio./s | 3,10 Mio./s | 2,87 Mio./s |

Die 27 Intervallversuche verarbeiteten je 524.288 Belegungen auf CPU 5. Alle neun Vergleiche je AIG ergaben dieselbe Trefferzahl und Treffermasken-Prüfsumme. Aus den AVX2-Durchsätzen ergeben sich hochgerechnete Vollraum-Kernzeiten von etwa 0,58 s, 1,32 s und 5,42 s. Sie liegen nahe an den jeweiligen M36-Prognosen von 0,61 s, 1,35 s und 5,61 s. Die breiteren Leistungsentscheidungen folgen aus M38. Die Intervall-CSV und exakten Aufrufe stehen in `results/ryzen7600/m37-intervals/`. Der Release hat SHA-256 `95919e85b13c0e6ad1d9b2b59f55b76a8eff16830960bf3011119cf423c01b2c`, der Quellpatch SHA-256 `905608a5db402a9a620c9007a8a17fea97b55ba5f671130eaa3edb283f30f3e4`.

## M38 · Gruppierung und ternäre Logik

Die gruppierten ternären Varianten ersetzen die drei booleschen Auswahloperationen eines MUX durch `VPTERNLOGQ` mit Immediate `0xca`. Der unabhängige Intervalltest prüft alle Belegungen des gemischten AND-, XOR- und MUX-Netzes. Das Disassembly bestätigt `VPTERNLOGQ` mit ZMM in der 512-Bit-Variante und mit YMM in der AVX512VL-Kontrolle. Die direkte 512-Bit-Variante behält die einzeln ausgeführten booleschen Operationen. Release- und ASan/UBSan-Schaltungs- und Policy-Tests bestanden.

Die erste Reihe umfasst acht Kernel an neun öffentlichen oder frischen AIGs und rotiert die Reihenfolge. Portabel, AVX2 und AVX512F wurden jeweils mit gleicher Gruppierung verglichen. Alle 216 Versuche stimmten bei Trefferzahl und Maskenprüfsumme pro Intervall überein. Gegenüber gruppiertem AVX2 lag die direkte 512-Bit-Variante im Median der neun Fallfaktoren bei 1,015×, die ternäre bei 1,016× und die 256-Bit-EVEX-Kontrolle bei 0,667×. Alle Rohdaten enthalten Setup- und Evaluationszeit, Durchsatz, ns pro Belegung, CLI-Walltime und RSS. Das Programm `perf` war auf dem Messsystem nicht verfügbar.

Für die knappen und kurzen Intervalle folgten elf rotierende Wiederholungen auf vier Fällen. Die Werte sind Mediane in Millionen Belegungen pro Sekunde.

| AIG | AVX2 gruppiert | AVX512F gruppiert | AVX512F ternär gruppiert |
|---|---:|---:|---:|
| 16 Bit öffentlich | 3,229 | 3,181 | 3,218 |
| 24 Bit öffentlich | 3,173 | 2,821 | 2,795 |
| 22 Bit frisch, früher Treffer | 3,460 | 3,614 | 3,589 |
| 24 Bit frisch, später Treffer | 3,112 | 2,803 | 2,780 |

Mit höherem Durchsatz auf dem späten 24-Bit-Fall wurde die direkte 512-Bit-Variante für den verifizierten CLI-Vergleich ausgewählt. Die Dateien `results/ryzen7600/m38-intervals/trials.csv` und `m38-tight-intervals/trials.csv` enthalten die 348 Einzelversuche. Der Release hat SHA-256 `c5aedbe4cec5619350e727ffd9a23ddc7a9b3a9240046bf6f59bec18c04a1c4d`. Der Quellpatch hat SHA-256 `db6387be4e8a41b7b5992f3491f8fd4002496940ae242778226d1c93a66a76b3`.

Die normale Solverreihe hielt Support und Budget bei 24 Bit und 5 s. Der verifizierte CLI-Vergleich zeigte für AIG bei 21 Bit 0,627 s für AVX2 und 0,609 s für AVX512F, bei 24 Bit 1,377 s und 1,517 s. Einschließlich Prüfung lagen die 24-Bit-Mediane bei 1,746 s und 1,868 s. Die drei frischen AIGs wurden von beiden SIMD-Kernen gelöst. Ihre Medianfaktoren der Solverzeit lagen bei 1,033×, 1,027× und 1,016× zugunsten von AVX512F. Beim direkten späten 24-Bit-CNF verifizierte gruppiertes AVX2 zwei von drei Antworten. Die direkte AVX512F-Variante hatte in drei Versuchen jeweils 5 s Kernzeit ausgeschöpft. Die 12-Bit-CNF zeigte 0,111 s für die automatische, hier ungruppierte AVX2-Auswahl gegenüber 0,116 s für gruppiertes AVX2.

Die Kriterien für automatische AVX-512-Auswahl wurden verfehlt. Für weitere Vergleiche gilt AVX2 als Hauptkern. Die AVX-512- und AVX512VL-Varianten sind explizit wählbar. Die 132 verifizierten bzw. zeitbegrenzten CLI-Versuche stehen in `results/ryzen7600/m38-trials.csv`. Die Aufrufe sind in `run-m38-intervals.sh` und `run-m38-solver.sh` dokumentiert.

## M39 · Aufbau kleiner CNFs

Die Profilierung mit unverändertem Indexweg verwendete 2, 8, 12 und 16 freie Bits. Alle zwölf Antworten wurden verifiziert. Zeiten in der Tabelle sind Mediane in Millisekunden. Die Modellprüfung in der Tabelle läuft innerhalb des Solvers auf den vollständigen Originalklauseln. Der unabhängige Prüfer ist zusätzlich im Export erfasst.

| Phase | 8 Bit | 12 Bit |
|---|---:|---:|
| DIMACS lesen | 15,55 | 15,53 |
| Klauseln sammeln | 1,69 | 1,66 |
| Dreierklauseln normalisieren und sortieren | 26,04 | 26,47 |
| AND-Richtung bestimmen | 3,73 | 3,76 |
| Mehrheitsmuster erkennen | 13,26 | 13,32 |
| MUX-Muster erkennen | 17,88 | 17,98 |
| Paritätsindex aufbauen | 10,21 | 10,27 |
| Paritäten orientieren | 0,08 | 0,09 |
| Klauselabdeckung prüfen | 11,39 | 11,48 |
| Topologisch ordnen | 1,90 | 1,88 |
| Modell zurückübersetzen | 0,12 | 0,12 |
| Modell auf Originalklauseln prüfen | 0,57 | 0,58 |

Die Sortierung ist die teuerste einzelne Phase. `--cnf-recovery-index=keyed` berechnet pro Dreierklausel einmal den Sortierschlüssel und behält die ursprüngliche Literalreihenfolge für die Orientierung. `shared` verwendet denselben Index für Mehrheits- und MUX-Muster. `keyed-shared` aktiviert beide Änderungen, `separate` dient als Kontrolle im selben Release. Die Messung verwendet für alle vier Varianten ungruppiertes AVX2. Die Profil-Rohdaten stehen in `results/ryzen7600/m39-profile.csv`. Der Profilbuild hat SHA-256 `f98b32208e70fae810cc7f48a49721919fa72daa11148462636a4b4f8afa1d7f`.

Die Kombination reduzierte die Sortierphase von 26,0–26,3 ms auf 5,2 ms. Die Solverzeiten messen jeweils einen frisch gestarteten Prozess. Bei den öffentlichen 8- und 12-Bit-Fällen wurden elf abwechselnde Wiederholungen pro Variante verwendet.

| Kontrolle | Baseline, s | Separater Index im selben Build, s | Kombination, s | Senkung gegen Baseline |
|---|---:|---:|---:|---:|
| Öffentlich 8 Bit | 0,10969 | 0,10884 | 0,08322 | 24,14 % |
| Öffentlich 12 Bit | 0,11148 | 0,11016 | 0,08374 | 24,88 % |
| Frisch 8 Bit, früher Treffer | 0,11089 | 0,11023 | 0,08345 | 24,75 % |
| Frisch 8 Bit, später Treffer | 0,11181 | 0,11061 | 0,08447 | 24,45 % |
| Frisch 12 Bit, früher Treffer | 0,11165 | 0,11050 | 0,08340 | 25,30 % |
| Frisch 12 Bit, später Treffer | 0,11411 | 0,11258 | 0,08560 | 24,99 % |

Die 25-%-Schwelle wurde auf der geforderten Kombination aus öffentlicher und frischer Reihe knapp verfehlt. Die Indexvarianten bleiben explizite Versuchsoptionen. Einschließlich unabhängiger Prüfung sank der öffentliche Median bei 12 Bit von 0,568 s auf 0,536 s.

Die automatische Auswahl übersprang Recovery bei der umgeordneten öffentlichen CNF. Nach vier protokollierten Timeouts wurde dieser Teilversuch unterbrochen und der Recovery-Pfad für die dafür vorgesehenen Kontrollen explizit aktiviert. Mit `--cnf-circuit=large` wurden alle 36 Läufe der vier umgeordneten bzw. permutierten Fälle verifiziert. Die Kombination war dabei rund 26–29 % schneller als die eingefrorene Baseline. Die unstrukturierten Kontrollen lieferten 30 geprüfte UNSAT-Ergebnisse. Der Schaltungstest bestätigt auch bei widersprüchlicher Restklausel die Modellverwerfung und anschließend einen gültigen UNSAT-Beweis.

Einzelversuche und Prüferdaten stehen in `results/ryzen7600/m39-trials.csv`. Der Ablationsbuild hat SHA-256 `e807dcd972435a821819494bbe79cf686cfe8f0c9c554b19d755f0b4b733d28c`. Der Quellpatch hat SHA-256 `d89720a977168751ba2a2fbf17f6989058ff04df42f821a2ae07fd29f755d3e1`.

Im direkten Kissat-Vergleich auf CPU 5 liefen drei alternierende Paare pro Fall bei 60 s Limit. Alle zwölf Modelle und SHA-Digests sind verifiziert. Die geschätzten Restabstände teilen den veröffentlichten Kissat/Frobenius-Faktor durch den lokal gemessenen Faktor.

| Fall | Hybrid mit kombiniertem Index, s | Kissat 4.0.4, s | Lokaler Faktor | Rest zum Tweet | Rest zur späteren Tabelle |
|---|---:|---:|---:|---:|---:|
| 8 Bit | 0,08315 | 0,59884 | 7,20× | 1,03× | 2,16× |
| 12 Bit | 0,08376 | 16,14283 | 192,73× | 1,04× | 2,63× |

Die veröffentlichten Zeiten sind in [der Referenztabelle](baseline-sha.csv) erfasst. Der gepaarte Ryzen-Export liegt unter `results/ryzen7600/m39-kissat-pairs.csv`.

## M40 · Höhere Bitbreiten

Der explizite Supportschalter reicht auf x86-64 bis 32. Die Suche hält weiter nur den aktuellen Stapel im Speicher. Der Schaltungstest überprüft die letzten fünf Belegungen des 32-Bit-Suchraums und deren Treffermaske. Treffer und zurückübersetzte Modelle werden bei den normalen Läufen unabhängig geprüft. Release- und ASan/UBSan-Schaltungs- und Policy-Tests bestanden.

`--packed-fold-parity` fasst die Eingangsinversionen eines XORs zusammen. Die Gruppierung und die Scratch-Belegung folgen demselben Auswertungsplan. Die 54 festen Intervallversuche verwendeten öffentliche AIGs bei 21, 22, 24, 26, 28, 30 und 32 Bit sowie zwei späte frische AIGs. Alle Maskenprüfsummen stimmen je Aufgabe überein. Der Durchsatzfaktor der Faltung gegen unverändertes AVX2 betrug im Median 0,915×. Beim frischen 24-Bit-AIG lagen die Mediane bei 3,078 Mio./s und 2,889 Mio./s. Auch die normalen CLI-Versuche sprechen für den unveränderten Kern. Mit einem Budgetdeckel von 7 s verifizierte er drei von drei späten direkten 24-Bit-CNFs in median 4,482 s. Die gefaltete Variante verifizierte ebenfalls drei von drei in median 4,855 s. Die Faltung bleibt eine explizite Versuchsoption.

| Öffentliche CNF | Grenze 24 | Grenze 32, unveränderter Kern | Grenze 32, XOR-Faltung |
|---|---|---|---|
| 25 Bit | Timeout bei 18 s | verifiziert in 1,207 s | verifiziert in 1,264 s |
| 26 Bit | Timeout bei 18 s | verifiziert in 10,994 s | verifiziert in 11,269 s |
| 28, 30 und 32 Bit | je Timeout bei 18 s | je Timeout bei 18 s | je Timeout bei 18 s |

Für die Hochbit-Piloten galt ein Kernbudget von höchstens 15 s. Bei 32 Bit verarbeitete der unveränderte Kernel rund 50,95 Millionen Belegungen vor dem internen Zeitlimit. Aus diesem Durchsatz würde der gesamte 32-Bit-Suchraum grob 21 Minuten Kernzeit benötigen. Die Hochrechnung ist eine Schätzung. Die öffentlichen 25- und 26-Bit-Treffer wurden gegen Originalklauseln und Digest geprüft.

Die Primärdaten liegen in `results/ryzen7600/m40-intervals/trials.csv` und `m40-trials.csv`. Die Aufrufe stehen in `run-m40-intervals.sh` und `run-m40-end-to-end.sh`. Der Release hat SHA-256 `71fd5774dfe6b26c950c21a5c96ac0f99cc764575bf77d524b9dc53698821251`, der Quellpatch SHA-256 `dffa3be52ba338470024a91df3e3344cf1c09f3dcaa496ce9b69c6308db7ac6f`.

Bei 26 Bit folgten drei abwechselnde Bestätigungsläufe je Variante im 18-s-Protokoll. Mit Grenze 26 und unverändertem gruppiertem AVX2 waren 3/3 Antworten verifiziert. Die Zeiten lagen bei 11,184–11,240 s (Median 11,202 s). Die eingefrorene Baseline und die Grenze 24 im selben Build erreichten jeweils dreimal das äußere Limit. Die Bestätigung steht in `results/ryzen7600/m40-confirm.csv`.

## M41 · Ryzen-Profil

`--frobenius=ryzen` verwendet die adaptive Schaltungsrekonstruktion und deren Abdeckungskontrolle. Für Schaltungen ab 30.000 Knoten erlaubt das Profil bis zu 26 freie Eingänge. Die Obergrenze beträgt 5 s bei 21–23, 7 s bei 24 und 15 s bei 25–26 freien Eingängen. Die Durchsatzschätzung aus den ersten Stapeln kann das tatsächliche Budget weiter verkleinern. Bis 20 freie Eingänge gilt die bisherige 900-ms-Obergrenze. Die Größengrenze hält beispielsweise die gemischte 16-Runden-SHA-CNF mit 32 Eingängen und rund 7.400 erkannten Gattern auf ihrem bisherigen Pfad.

Die automatische Auswahl verwendet ungruppiertes AVX2 für kurze und gruppiertes AVX2 für größere Schaltungen mit mindestens 15 freien Eingängen und 60.000 Knoten. Die Laufzeitprüfung erlaubt auf Rechnern ohne AVX2 den entsprechenden portablen Kernel. AVX-512, XOR-Faltung und die CNF-Indexvarianten sind explizite Schalter. Nach abgebrochener oder erschöpfter gepackter Suche übernimmt der vollständige Solver.

Die [Reproduktionsanleitung](ryzen7600-reproduce.md) enthält die vorbereitenden Aufrufe, einen kurzen verifizierten Vergleich und die vollständigen Abschlussbefehle.

Die gemischte Suite verwendet das 30-s-Limit mit unabhängiger Modell- und Beweisprüfung. Der Opt-out verwendet das bisherige adaptive Profil im selben Build. Release und ASan/UBSan bestanden vor dieser Reihe jeweils alle zwölf CTest-Ziele.

| Profil | Verifiziert | SAT | UNSAT | PAR-2, s |
|---|---:|---:|---:|---:|
| Eingefrorene Ryzen-Baseline | 29/30 | 19 | 10 | 66,943 |
| Adaptive Kontrolle im selben Build | 29/30 | 19 | 10 | 66,941 |
| Ryzen-Profil | 29/30 | 19 | 10 | 66,939 |

Das Ryzen-Profil bestätigte alle 29 Fälle der Baseline einschließlich der XOR- und Multipliziererbeweise. Der offene gemischte Fall `sha256_64r_k16_unsat` erreichte bei allen drei Varianten das Limit. Die 90 Ergebnisse stehen in `results/ryzen7600/m41-mixed.csv`. Die Byte-identisch verifizierten Archive der großen unvollständigen Beweise sind in `m41-timeout-proof-archives.txt` aufgeführt.

Die öffentliche CNF-Kurzreihe verwendete 18 s je Versuch und Stopp nach drei aufeinanderfolgenden Timeouts pro Profil. Das Ryzen-Profil verifizierte 26/32 Fälle gegenüber 20/32 der Baseline. Die PAR-2-Summen dieses Kurzprotokolls betragen 234,962 s und 434,500 s. Für den größten geprüften Fall bei 26 Bit betrugen Solverzeit und unabhängige Prüfdauer 11,153 s und 0,461 s. Der Export `results/ryzen7600/m41-public.csv` enthält auch die jeweils ausgelassenen Fälle.

Alle 15 historischen Regressionseingaben wurden von beiden Profilen verifiziert. Sie umfassen die früheren frischen SHA-Fälle, die M26-Umsortierungen mit explizit aktivierter Recovery, die M27-Wortfälle und den M31-Multiplizierer-Gegenbeweis. Die Ergebnisse stehen in `results/ryzen7600/m41-legacy-controls.csv`.

Der getestete Release hat SHA-256 `48667a9dbb54495e2d945afb679b02007976f6c249d2363dabbe548bb651722c`. Der Debug-Build hat SHA-256 `2d9af171c8466e2ee50d6e26ff42f5f04e0fc98e392433b5c7c7692e1072f171`. Die separaten Archive in `results/ryzen7600/archives/` enthalten den Rust-Compiler und die expandierten Eingaben aus M35. Beide Archive wurden vor dem Freigeben des Speicherplatzes byteweise mit ihren Ursprungsordnern verglichen. Für die abgeschlossenen M35-Läufe können sie mit `zstd -dc ARCHIV | tar -xf -` aus der Wurzel des Worktrees zurückgespielt werden.

Quellstand und Profil wurden im lokalen Commit `c5ce9577b7b61469c68f4cffe47fbf83076cadc4` vor dem ersten Lauf auf den neuen Holdouts eingefroren. Der anschließende Buildnachweis enthält diesen Commit und bestätigt denselben SHA-256-Wert des getesteten Releases. Jede der sechs zurückgehaltenen Aufgaben wurde als AIG, direkt als CNF und als CNF mit permutierten Variablen-IDs bei 10 s geprüft.

| Holdout-Repräsentation | Ryzen-Baseline | Ryzen-Profil |
|---|---:|---:|
| AIG | 0/6 | 6/6 |
| CNF | 0/6 | 6/6 |
| Permutierte CNF | 0/6 | 5/6 |
| Insgesamt verifiziert | 0/18 | 17/18 |
| PAR-2, s | 360,000 | 39,330 |

Die frühe permutierte 21-Bit-CNF blieb im Ryzen-Profil der einzige offene Fall. Für jede gelöste Repräsentation wurden das Originalmodell und der SHA-Digest geprüft. Die Einzelzeiten, Limits und Hashes stehen in `results/ryzen7600/m41-holdout.csv`. Der Holdout wurde mit dem eingefrorenen Profil ausgewertet.

## Zusatzpilot · CryptoMiniSat

Der festgelegte CryptoMiniSat-Quellstand `97c6efeae45d93c45d2ebc3e4e83c2014c79513d` entspricht Version 5.18.0. Die lokal gebaute Datei hat SHA-256 `1c9d0390881f4aea4e227c984e50d2c2e2e382c2595cc45f40a54871fd6dcf5d`. Mit `--threads 1 --verb 0 --seed 0` lief je ein Paar auf identischen DIMACS-Bytes und CPU 5. Das äußere Limit betrug 10 s. Der Test verwendete Standardoptionen auf CNF und sagt etwas über diese drei konkreten Fälle aus.

| Freie Bits | Ryzen-Profil, Solver / geprüft gesamt | CryptoMiniSat, Solver / geprüft gesamt |
|---|---:|---:|
| 2 | 0,108 s / 0,588 s | 3,318 s / 3,759 s |
| 8 | 0,110 s / 0,568 s | Timeout bei 10 s |
| 12 | 0,110 s / 0,561 s | Timeout bei 10 s |

Alle vier gefundenen Antworten wurden gegen die Originalklauseln und den SHA-Digest geprüft. Der Pilot liegt in `results/ryzen7600/cryptominisat-pilot/`. `compare-cryptominisat.py` enthält die exakten Aufrufe und verwendeten Verifier.

## M42 · Abschlussmessung

Die Abschlussmessung verwendet den eingefrorenen Release aus Commit `c5ce957` und dieselbe Ryzen-Baseline. Die gemischte Reihe wurde vollständig bei 30 s pro Lauf ausgeführt. Die zugehörigen SAT-Modelle und UNSAT-Beweise wurden unabhängig geprüft.

| Profil | Verifiziert | PAR-2, s |
|---|---:|---:|
| Ryzen-Profil | 29/30 | 66,958 |
| Übertragenes Kissat 4.0.4 | 24/30 | 378,392 |

Das Ryzen-Profil gewann 15 der 24 gemeinsam verifizierten Paare. Der Median der gepaarten Solverzeitfaktoren betrug 2,626×. `results/ryzen7600/m42-mixed.csv` und `m42-mixed-summary.md` enthalten sämtliche Einzelzeiten, Prüfdauern und Summen. Hashgeprüfte Archive unvollständiger Beweise stehen in `m42-timeout-proof-archives.txt`. Der vollständige Ablauf und die Telemetrie liegen unter `m42.log` und `m42-telemetry-*.csv`.

### Zwischenstand der 300-s-Reihen am 27.11.2026

Bis zum geplanten Messende um 22:42 Uhr CET wurden in der CNF-Reihe die Fälle mit 1–17 freien Bits für alle drei Profile ausgewertet. Kissat erreichte bei 17 Bit das 300-s-Limit. Der 18-Bit-Kissat-Lauf wurde beim Messende während der Suche unterbrochen und hat keine Ergebniszeile. Der nächste vollständige Versuch beginnt für alle Profile bei 18 Bit. Die AIG-Abschlussreihe steht noch aus.

| Profil | Verifiziert, 1–17 Bit | Timeouts | PAR-2 für diesen Ausschnitt, s |
|---|---:|---:|---:|
| Eingefrorene Ryzen-Baseline | 17/17 | 0 | 1,831 |
| Ryzen-Profil | 17/17 | 0 | 1,817 |
| Kissat 4.0.4 | 16/17 | 1 | 944,236 |

Das Ryzen-Profil gewann 15/17 der gemeinsam verifizierten Paare gegen die lokale Baseline bei einem Medianfaktor von 1,009×. Gegen Kissat gewann es 14/16 bei 6,285× im Median. Die Zahlen gelten für diese gemeinsam verifizierten Fälle. Das 18-s-Protokoll in M41 misst die Abdeckung über alle 32 Fälle.

Der lokale Faktor ist die Kissat-Solverzeit geteilt durch die Zeit des Ryzen-Profils. Für den geschätzten Restabstand wird der veröffentlichte Kissat/Frobenius-Faktor auf dem Ryzen 9 5950X durch den lokalen Faktor geteilt. Wo ein veröffentlichter Kissat-Lauf das Limit erreichte, fehlt eine gemessene Zeit für diese Schätzung. [Referenzdaten](baseline-sha.csv) · [Tweet-Stand](https://github.com/lukehutch/SAT-benchmarks/blob/3206f869d2c591ee3630535b2dc797ea13150475/sha256-64r-nonce-scaling/README.md) · [Späterer Vergleichsstand](https://github.com/lukehutch/SAT-benchmarks/blob/96b57c7b7e3ed8261f5b647f6253edf97d0c2528/sha256-64r-nonce-scaling/README.md)

| Freie Bits | Ryzen-Profil, s | Kissat lokal, s | Lokaler Faktor | Rest zum Tweet | Rest zum späteren Vergleich |
|---:|---:|---:|---:|---:|---:|
| 1 | 0,002628 | 0,001816 | 0,691× | 1,339× | 1,287× |
| 2 | 0,107452 | 0,041062 | 0,382× | 1,815× | 3,590× |
| 3 | 0,108232 | 0,209092 | 1,932× | 1,520× | 3,395× |
| 4 | 0,107745 | 0,234258 | 2,174× | 1,675× | 4,230× |
| 5 | 0,109466 | 0,245283 | 2,241× | 1,656× | 3,096× |
| 6 | 0,108379 | 0,416849 | 3,846× | 1,410× | 3,467× |
| 7 | 0,108930 | 0,451016 | 4,140× | 1,504× | 3,563× |
| 8 | 0,109467 | 0,599326 | 5,475× | 1,359× | 2,846× |
| 9 | 0,110508 | 1,208700 | 10,938× | 1,403× | 2,949× |
| 10 | 0,108953 | 5,446911 | 49,993× | 1,324× | 2,905× |
| 11 | 0,109783 | 0,778932 | 7,095× | 1,378× | 3,732× |
| 12 | 0,110671 | 16,185270 | 146,247× | 1,366× | 3,464× |
| 13 | 0,112116 | 15,704190 | 140,071× | 1,386× | 2,987× |
| 14 | 0,115828 | 36,110891 | 311,764× | 1,304× | 3,190× |
| 15 | 0,122318 | 24,353909 | 199,103× | 1,395× | 3,174× |
| 16 | 0,124679 | 242,248411 | 1942,972× | – | – |
| 17 | 0,139553 | >300 | >2149× | – | – |

`results/ryzen7600/final-trials.csv` enthält die abgeschlossenen Einzelversuche. `final-summary.md` führt für jedes verifizierte Modell Solverzeit, Prüfdauer und Gesamtzeit separat aus. Der Export enthält die vollständige Mixed-Reihe sowie den abgeschlossenen Teil der CNF-Reihe. `run-m42.sh` setzt die vorhandenen Laufordner mit unveränderten Binärdateien, CPU 5 und den ursprünglichen Limits fort.

Release und ASan/UBSan bestanden unmittelbar vor dem Einfrieren jeweils 12/12 Tests. Die sechs eingefrorenen Dateien wurden nach dem Messende nochmals per SHA-256 geprüft. Die Abschlussläufe verwendeten die vor dem Holdout gebauten Solver.
