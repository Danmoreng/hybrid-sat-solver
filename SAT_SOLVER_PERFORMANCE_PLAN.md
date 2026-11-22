# Performance-Plan für den Hybrid-SAT-Solver

**Stand 22. November 2026 · Anschluss an M12 · Acht geplante Experimente M13–M20**

Das nächste Release soll zwei Dinge besser können: Äquivalenz von Rechenschaltungen mit einem kurzen, unabhängig prüfbaren Beweis zeigen und auf bisher ungesehenen CNFs mehr verifizierte Antworten pro Rechenstunde liefern. Die erste Implementierung ist ein 8×8-Multiplizierervergleich. Die schnellste Gelegenheit, die aktuelle 30er-Suite zu verbessern, liegt dagegen bei M15 und M16.

## Ausgangspunkt und Vergleich

Bezugsstand ist Commit `2b88ce6`, gemessene Release-Binärdatei `040dd6ca66f4eaeea014376a88ca131628089afa7d0376cfd185ccfb3298a537`. Auf 30 identischen CNFs beträgt die Summe der Fallmediane 397 ms für den Hybrid und 8.413 ms für Kissat. Einschließlich unabhängiger Prüfung sind es 2.981 und 13.605 ms. Der Hybrid gewinnt 14 der 30 Einzelvergleiche. Auf vier öffentlichen Wettbewerbsformeln verifizieren beide bei 60 Sekunden Limit je einen Fall. Das begründet zwei getrennte Release-Kennzahlen für strukturierte und öffentliche Eingaben. [Einzelmessungen](docs/cnf-recovery-trials.csv) · [Bisherige Versuche](docs/follow-up-evidence.md)

Vor der ersten Codeänderung die fehlenden Referenzwerte für den Bezugsstand auf denselben 30 CNFs erfassen. Bei jeder schnellen Iteration gegen das eingefrorene Release und die Variante mit einzeln abgeschaltetem Verfahren messen. Zum Release dieselben Eingabebytes auch an **Kissat 4.0.4, CaDiCaL 3.1.0 mit vollständiger Modellausgabe und CryptoMiniSat 5.18.0** geben. Für Paritätsfälle bei CryptoMiniSat Standard- und dokumentierte Gauß-Konfiguration prüfen. Native XOR-Eingaben und AIGER-Quellen erhalten jeweils einen eigenen Vergleich ab derselben Quelle, bei AIGER zusätzlich mit ABC. [Fixierte Versionen](dependencies.lock.json) · [Vorhandene Profile](tools/bench/profiles.py)

## M13 · Arithmetische Äquivalenz mit kurzen Beweisen zeigen

**Versuch.** Einen Array- und einen Wallace-Multiplizierer mit denselben vorzeichenlosen Eingängen bauen. Ein Miter fragt, ob sich irgendein Ausgangsbit unterscheidet. Erst 6×6 und 8×8 gegen den vorhandenen Polynom-Piloten und ABC messen, danach Ripple-Carry- gegen Präfixaddierer mit 16 und 32 Bit. Die neue Arbeit ist die automatische Erkennung von Teilprodukten und Überträgen im normalen Schaltungspfad. Für lokal gleichwertige Teilschaltungen eine prüfbare Ersetzung erzeugen, verbleibende Unterschiede an CaDiCaL geben. Die lokale Beweiskette muss den ursprünglichen Miter und alle Eingabebits abdecken. [Vorhandener Multiplizierer-Pilot](docs/multiplier-polynomial-results.md) · [Vorhandene Carry-Regel](docs/pb-carry-results.md)

**Entscheidung.** Auf beiden eingefrorenen Multiplizierergrößen mindestens 2× schneller als der bisherige Schaltungspfad einschließlich Prüfung oder einen bislang offenen Fall verifiziert lösen. Zusätzlich die Zeit des bestehenden Piloten ausweisen. Vertauschte Überträge und ein Fehler, der nur bei einem einzigen Operandenpaar auftritt, müssen gültige Gegenbeispiele ergeben. Der erschöpfende Kleinbreitenprüfer dient als Orakel.

## M14 · Prozessstart, Einlesen und Beweisausgabe billiger machen

**Versuch.** Beim Taubenschlagfall stehen rund 4,60 ms Gesamtzeit nur 0,16 ms für die erkannte Widerlegung samt Beweisausgabe gegenüber. Zeitstempel im Elternprozess und Solver für Start, Parse, Hashbindung, Backend-Aufbau, Beweisschluss und Modellrückgabe erfassen. Den größten Kostenblock zuerst im normalen CLI senken. Zusätzlich einen Stapelbetrieb im selben Prozess mit vollständig frischem Solverzustand pro Eingabe erproben. Dieselbe gemischte Liste in wechselnder Reihenfolge abarbeiten und nach einem Eingabefehler die nächste Aufgabe prüfen. [Zeitdaten](docs/cnf-recovery-trials.csv) · [Bisherige Beweisprofile](docs/adaptive-proof-results.md)

**Entscheidung.** Auf kurzen Fällen mindestens 20 % weniger kalte Ende-zu-Ende-Zeit oder 2× höheren Stapeldurchsatz erzielen. Beide Zahlen separat ausweisen. Der Stapeltest muss auch bei wechselnden Annahmen, SAT/UNSAT-Wechseln und unterschiedlichen Beweisdateien dieselben geprüften Antworten wie Einzelprozesse liefern.

## M15 · Die Suche auf zufälliger 4-CNF verbessern

**Versuch.** `30-random4-near-threshold` kostet 146 der 397 ms, davon rund 140 ms in der Suche. Auf unabhängig erzeugten 4-CNFs um dieselbe Klauseldichte zuerst Konflikte, Entscheidungen, Propagationen und Neustarts messen. Drei Varianten einzeln gegen die bisherige CaDiCaL-Konfiguration prüfen: gewöhnliche Suche, kurzer lokaler Suchlauf mit festem Arbeitstaktbudget und Übernahme der besten gefundenen Variablenbelegung als Startphasen für CDCL. Der bisherige lokale Suchversuch liefert die Kontrolle für gepflanzte 3-CNF. [Generatorparameter](benchmarks/analogue30.json) · [Früherer 3-CNF-Versuch](docs/local-search-gate-results.md)

**Entscheidung.** Mindestens 20 % weniger verifizierten PAR-2 auf einer vorab festgelegten Serie neuer 4-CNF-Seeds mit mehreren Dichten. SAT und UNSAT getrennt aufschlüsseln. Die 146-ms-Einzelinstanz dient der Diagnose. Über die Übernahme entscheiden die neuen Seeds und Kontrollen mit gemischten Klauselbreiten.

## M16 · Doppelte Schaltungsteile vor dem Backend zusammenfassen

**Versuch.** `13-duplicate-equivalence` kostet rund 52 ms. Im gemessenen Lauf entfallen etwa 11 ms auf die Eingabeverarbeitung und 21 ms auf das Laden ins Backend. Der AIGER-Pfad beherrscht bereits strukturelles Hashing. Für gewöhnliche CNF vollständig definierte, identische Gatter finden und deren Gleichheit vor dem Backend-Laden nutzen. Zuerst nur exakt übereinstimmende Operanden und Polaritäten behandeln. Jede Zusammenlegung durch eine prüfbare Äquivalenz begründen und die Rückabbildung auf die ursprünglichen Variablen behalten. [Schaltungsoptimierer](src/circuit/optimize.cpp) · [Ergebnisse auf Originalschaltungen](docs/m2-results.md)

**Entscheidung.** Mindestens 30 % weniger kalte Solverzeit auf frischen Mitern mit mehrfach vorkommenden Teilnetzen, bei ebenfalls sinkender Zeit einschließlich Prüfung. Anzahl geladener Klauseln und Proofbytes messen. Fast gleiche Teilnetze mit einem invertierten Signal sowie Schaltungen ohne Duplikate sind Gegenproben.

## M17 · Schaltungen in gemischter CNF zurückgewinnen

**Versuch.** Die aktuelle Erkennung benötigt eine vollständige Überdeckung durch vorzeichenbehaftete AND-Definitionen und höchstens 17 freie Variablen. Als Erstes vollständige XOR- und Multiplexer-Definitionen ergänzen. Danach einen Teilkegel simulieren und zunächst nur dessen Eingangsbelegung als Suchvorschlag an CDCL geben. Zusätzliche Klauseln bleiben im vollständigen Problem, jedes SAT-Modell wird an allen Originalklauseln geprüft. Die drei Änderungen getrennt messen. [Aktuelle Erkennung](src/circuit/recover.cpp) · [Bestehender Breitenvergleich](tools/bench/recovered_circuits.py)

**Entscheidung.** Auf neu erzeugten gemischten Fällen mindestens 25 % weniger verifizierten PAR-2 gegenüber der heutigen AND-Erkennung. Dieselben Formeln mit umnummerierten Variablen, umgedrehten Vorzeichen und vertauschten Klauseln prüfen. Fehlende Definitionsklauseln, zyklische Kandidaten und eine widersprechende Restklausel testen die Rückkehr zum vollständigen Solver.

## M18 · Kleine rekonstruierte Schaltungen auch für UNSAT nutzen

**Versuch.** Die bitparallele Suche liefert heute schnell SAT-Zeugen. Ein Durchlauf ohne Treffer geht zurück an CDCL. Für vollständig rekonstruierte CNFs mit kleinem Eingangssupport die Eingabebelegungen anhand weniger Primärbits in disjunkte Teilräume aufteilen. Für jeden leeren Teilraum eine vom Backend belegte Ausschlussklausel ableiten und die Ausschlüsse zu einem prüfbaren Beweis für die ursprüngliche CNF zusammensetzen. Mit 8–12 Eingängen beginnen, dann bis 17 skalieren. Aufwand für alle Zweige und Zusammenführung mitzählen. [Bestehende Würfelversuche](docs/cube-and-conquer-results.md) · [Bitparallele Auswertung](src/circuit/packed.cpp)

**Entscheidung.** Bei identischem Zeitlimit mindestens einen zusätzlichen verifizierten UNSAT-Fall lösen oder auf neuen unerfüllbaren Kleinbreitenschaltungen mindestens 2× schneller einschließlich Prüfung sein. Ein Miter mit genau einer befriedigenden Belegung prüft die Vollständigkeit der Aufteilung. Steigen Beweisgröße und Prüfzeit schneller als die gesparte Suchzeit, bleibt die Methode experimentell.

## M19 · Paritätswidersprüche direkt aus der Graphstruktur beweisen

**Versuch.** Bei einem Tseitin-Graphen kommt jede Kantenvariable in genau zwei Knotengleichungen vor. Die XOR-Summe der Gleichungen einer zusammenhängenden Komponente lässt bei ungerader Gesamtladung den Widerspruch `0 = 1` übrig. Diesen Spezialfall aus bereits geprüften Gleichungen erkennen und ihre Herkunft direkt an den vorhandenen XOR-Prüfer übergeben. Gegen die bestehende Gauß-Elimination und gegen CryptoMiniSat mit aktiver Paritätsbehandlung messen. Frühere Verbesserungen am Pivot-Index blieben im Gesamtlauf nahezu wirkungslos. [XOR-Implementierung](src/algebra/xor.cpp) · [Pivot-Vergleich](docs/xor-index-results.md)

**Entscheidung.** Auf einer Größenreihe frischer Graphen einschließlich Prüfung mindestens 25 % gegenüber unserem heutigen Paritätspfad gewinnen. Kalte und interne Zeiten aus M14 getrennt berichten. Gerade Ladung, mehrere Komponenten und eine Variable mit drittem Vorkommen prüfen die Anwendbarkeit. Auch auf Kontrollfällen bleibt der allgemeine Paritätspfad verfügbar.

## M20 · Das Ein-Kern-Budget nach beobachtetem Fortschritt verteilen

**Versuch.** Auf den öffentlichen Fällen ist die verifizierte Abdeckung der entscheidende Engpass. Aus den Entwicklungsdaten bestimmen, wann ein kurzer Spezialversuch seine Kosten wieder einspielt. Drei feste Varianten vergleichen: bisherige Auswahl, neues Modul immer aktiv und begrenzter Versuch mit frühem Abbruch anhand beobachteter Arbeit. Geeignete Signale sind der Anteil vollständig erkannter Gatter, verwertbare Paritätsgleichungen oder Verbesserung während lokaler Suche. Auswahl, Vorverarbeitung, verworfene Arbeit und anschließende CDCL-Suche teilen sich einen Kern und dasselbe Zeitlimit. [Bestehende Auswahl](src/policy.cpp) · [Öffentliche Vergleichsläufe](docs/public-confirmation-results.md)

**Entscheidung.** Die ausgewählte Konfiguration auf vorab reservierten öffentlichen Instanzen prüfen. Ziel ist ein zusätzlicher verifizierter Fall bei mindestens gleicher Gesamtzahl und besserem PAR-2 oder mindestens 10 % niedrigerer PAR-2 bei gleicher Abdeckung. Antworten und Zeitüberschreitungen je Familie ausweisen. Bei zu wenigen abgeschlossenen Fällen bleibt die Aussage auf diese Stichprobe beschränkt.

## Ausführung und Release-Entscheidung

1. **Messbasis einfrieren.** Vor jedem Versuch Ziel- und Kontrollfamilien, Seeds, Eingabe-Hashes, Profile, Limits und Kernsekundenbudget festlegen. Die bisherigen 30 lokalen und bereits ausgewerteten öffentlichen Fälle dienen als Regressionstests. Für Bestätigung neue IDs ohne Überschneidung reservieren und erst nach dem Einfrieren der Konfiguration öffnen. Für M13 zuerst dieselben Ausgangsbits und Operandenbreiten für alle Schaltungsverfahren festschreiben.
2. **Zuerst M13–M16 ausführen.** M13 liefert die fachlich wichtigste Antwort, M14 die Messgrenze für kleine Fälle. M15 und M16 adressieren zusammen rund die Hälfte der aktuellen Suite-Zeit. Danach M17 und M18 getrennt aufbauen, M19 gegen den eingefrorenen Paritätspfad messen und erst in M20 die erfolgreichen Varianten kombinieren.
3. **Einheitlich auswerten.** Strukturierte Tests auf einem fest zugewiesenen Kern mit 30 Sekunden je Lauf und mindestens drei Wiederholungen in gemischter Reihenfolge ausführen. Für Millisekundenfälle mindestens elf Wiederholungen für die Auswahlentscheidung verwenden. Öffentliche Piloten starten bei 60 Sekunden, eine vorab budgetierte Bestätigung bei 300 Sekunden. Pro Lauf zählt die Solverzeit bei geprüftem Ergebnis, sonst zweimal das Solverlimit. Für den Suite-PAR-2 die Mediane dieser Werte pro Fall summieren, Prüfzeit zusätzlich ausweisen. Bei der öffentlichen Bestätigung ergeben 24 Fälle × 5 Profile × 1 Lauf × 300 Sekunden maximal 36.000 Solver-Kernsekunden. Zusätzliche CryptoMiniSat-Profile und Prüferzeit separat kalkulieren. Bei reinen Zeitvergleichen die Richtung `Referenzzeit / Kandidatenzeit` verwenden. Pro Fall den Faktor gegen Kissat und gegen die schnellste extern verifizierte Referenz zeigen, für die Gesamtwertung jeden Solver über seine eigenen Läufe bewerten.
4. **Übernahme begründen.** Die Prozentziele sind vorgeschlagene Entscheidungsschwellen. Für den Standardpfad gelten ein bestätigter Gewinn auf frischen Zielfällen, gültige Modelle und Beweise, bestandene Release- und Sanitizer-Tests sowie höchstens 5 % höherer PAR-2 auf den vorab benannten Kontrollfamilien bei gleicher oder besserer Abdeckung. Einen knappen oder stark streuenden Befund wiederholen. Pro Meilenstein Eingaben, Schalter zum Abschalten, Rohzeiten, Prüfkosten, negative Ergebnisse und Übernahmeentscheidung im Repository festhalten.

Die Frobenius-Tabelle bleibt eine Quelle für interessante Testfamilien. Ein Direktvergleich setzt die Originalinstanzen oder einen Generator mit überprüfbar identischer Ausgabe sowie die ursprünglichen Abfragen und Messgrenzen voraus. Eigene Array/Wallace-, Tseitin- und andere Generatoren bleiben als lokale Vergleichsfälle gekennzeichnet. [Erfasste Angaben und offene Voraussetzungen](benchmarks/tweet_reproduction.template.json)
