# Abschlussmessung M21–M32

Der adaptive Endbuild lief auf CPU 4 des Intel Core i7-8750H. Kissat 4.0.4 lief auf demselben
Kern und bei CNF auf identischen Eingabebytes. Die SHA-Reihen verwendeten 300 Sekunden je Lauf und
Stopp nach drei aufeinanderfolgenden Timeouts. Pro SHA-Antwort wurden Originalmodell bzw. Originalschaltung
und der rekonstruierte Digest unabhängig geprüft. Die gemischte Suite verwendete das 30-s-Limit
mit unabhängig geprüften SAT-Modellen und UNSAT-Beweisen. Einzelzeiten, Prüfdauer, Gesamtkosten,
RSS und Beweisbytes stehen in der CSV. [Einzelversuche](final-trials.csv)

Der gemessene Quellstand ist 52583cd. Release und ASan/UBSan bestanden vor der Endmessung
jeweils 12 von 12 Testzielen. [Endbuild und Aufruf](m32.md)

| Reihe | Kandidat verifiziert | Kandidat PAR-2, s | Referenz verifiziert | Referenz PAR-2, s |
|---|---:|---:|---:|---:|
| SHA CNF gegen Release | 20/32 | 7206.361 | 15/32 | 10659.162 |
| SHA AIG gegen Release | 20/32 | 7209.170 | 14/32 | 11181.039 |
| SHA CNF gegen Kissat lokal | 20/32 | 7206.361 | 15/32 | 10466.358 |
| Gemischt gegen Kissat lokal | 29/30 | 75.233 | 24/30 | 400.711 |

SHA CNF gegen Kissat. 13 Siege auf 15 gemeinsam verifizierten Fällen. Median der gepaarten Faktoren 5.9×.

Gemischte CNFs gegen Kissat. 14 Siege auf 24 gemeinsam verifizierten Fällen. Median der gepaarten Faktoren 3.05×.

## Öffentliche SHA-CNFs

Faktor bedeutet Kissat lokal geteilt durch Kandidat lokal. Der Restfaktor dividiert den Vorteil von
Frobenius gegenüber Kissat auf dem Ryzen 9 5950X durch diesen lokalen Faktor. Timeout-Schranken
stehen mit Größer- bzw. Kleinerzeichen in der Tabelle. Ausgelassene Fälle gehen mit 600 s in PAR-2 ein.

Die Release-Spalte stammt aus der historischen 300-s-Reihe mit gleichzeitig laufenden Fällen
auf mehreren physischen Kernen. Im isolierten 12-Bit-Release-Paar lagen die Restfaktoren bei
rund 35 und 88. Der 12-Bit-Kissat-Wert des Endvergleichs stammt aus M26. [Isolierte Ausgangspaare](baseline-kissat-pairs.csv) · [M26-Einzelversuche](m26-trials.csv)

| Bits | Release, s | Kandidat, s | Kissat lokal, s | Faktor | Rest Release zum Tweet / aktuell | Rest Kandidat zum Tweet / aktuell |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.003645 | 0.004224 | 0.003263 | 0.773× | 1.03× / 0.994× | 1.2× / 1.15× |
| 2 | 0.228006 | 0.266791 | 0.100871 | 0.378× | 1.57× / 3.1× | 1.83× / 3.63× |
| 3 | 0.259325 | 0.268301 | 0.536797 | 2× | 1.42× / 3.17× | 1.47× / 3.28× |
| 4 | 0.268457 | 0.268115 | 0.595803 | 2.22× | 1.64× / 4.14× | 1.64× / 4.14× |
| 5 | 0.662621 | 0.270704 | 0.624485 | 2.31× | 3.94× / 7.36× | 1.61× / 3.01× |
| 6 | 0.613718 | 0.269963 | 1.095843 | 4.06× | 3.04× / 7.47× | 1.34× / 3.28× |
| 7 | 1.783149 | 0.271075 | 1.177954 | 4.35× | 9.43× / 22.3× | 1.43× / 3.39× |
| 8 | 3.309220 | 0.270553 | 1.596085 | 5.9× | 15.4× / 32.3× | 1.26× / 2.64× |
| 9 | 5.886428 | 0.275780 | 3.179659 | 11.5× | 28.4× / 59.7× | 1.33× / 2.8× |
| 10 | 9.837953 | 0.271551 | 13.853879 | 51× | 47× / 103× | 1.3× / 2.85× |
| 11 | 8.850053 | 0.274829 | 2.075584 | 7.55× | 41.7× / 113× | 1.29× / 3.51× |
| 12 | 9.568867 | 0.275342 | 42.085184 | 153× | 45.4× / 115× | 1.31× / 3.31× |
| 13 | 98.659455 | 0.286690 | 40.827057 | 142× | 469× / 1.01e+03× | 1.36× / 2.94× |
| 14 | 128.488292 | 0.289915 | 95.886601 | 331× | 545× / 1.33e+03× | 1.23× / 3.01× |
| 15 | >300 | 0.306588 | 62.719340 | 205× | >1.33e+03× / >3.02e+03× | 1.36× / 3.09× |
| 16 | >300 | 0.307791 | >300 | >975× | – / – | – / – |
| 17 | 190.743047 | 0.365621 | >300 | >821× | – / – | – / – |
| 18 | >300 | 0.468679 | >300 | >640× | – / – | – / – |
| 19 | >300 | 0.675067 | ausgelassen | – | – / – | – / – |
| 20 | >300 | 0.673337 | ausgelassen | – | – / – | – / – |
| 21 | ausgelassen | >300 | ausgelassen | – | – / – | – / – |
| 22 | ausgelassen | >300 | ausgelassen | – | – / – | – / – |
| 23 | ausgelassen | >300 | ausgelassen | – | – / – | – / – |
| 24 | ausgelassen | ausgelassen | ausgelassen | – | – / – | – / – |
| 25 | ausgelassen | ausgelassen | ausgelassen | – | – / – | – / – |
| 26 | ausgelassen | ausgelassen | ausgelassen | – | – / – | – / – |
| 27 | ausgelassen | ausgelassen | ausgelassen | – | – / – | – / – |
| 28 | ausgelassen | ausgelassen | ausgelassen | – | – / – | – / – |
| 29 | ausgelassen | ausgelassen | ausgelassen | – | – / – | – / – |
| 30 | ausgelassen | ausgelassen | ausgelassen | – | – / – | – / – |
| 31 | ausgelassen | ausgelassen | ausgelassen | – | – / – | – / – |
| 32 | ausgelassen | ausgelassen | ausgelassen | – | – / – | – / – |

## Öffentliche SHA-AIGs

Die veröffentlichten AIG-Zeiten stammen vom Ryzen 9 5950X. Der direkte Vergleich
bleibt hardwareübergreifend. Die Konvertierung für die lokalen AIG-Kissat-Kontrollen
ist separat bei [M21](m21.md) und [M24](m24.md) ausgewiesen.

| Bits | Release, s | Kandidat, s | Frobenius Tweet, s | Frobenius aktuell, s |
|---:|---:|---:|---:|---:|
| 1 | 0.003551 | 0.004103 | 0.001320 | 0.002190 |
| 2 | 0.375287 | 0.318733 | 0.033380 | 0.014000 |
| 3 | 0.726826 | 0.424303 | 0.033150 | 0.013890 |
| 4 | 1.132347 | 0.426141 | 0.033310 | 0.014580 |
| 5 | 1.695782 | 0.422063 | 0.034020 | 0.015250 |
| 6 | 2.201758 | 0.424288 | 0.033720 | 0.017400 |
| 7 | 2.937013 | 0.426992 | 0.034650 | 0.020370 |
| 8 | 4.808649 | 0.429712 | 0.034020 | 0.018040 |
| 9 | 2.162353 | 0.430540 | 0.042000 | 0.016050 |
| 10 | 9.841064 | 0.430450 | 0.041970 | 0.020160 |
| 11 | 14.561122 | 0.430354 | 0.041340 | 0.016970 |
| 12 | 34.585571 | 0.434242 | 0.041890 | 0.019840 |
| 13 | 96.467738 | 0.437878 | 0.042580 | 0.022570 |
| 14 | 209.539846 | 0.449361 | 0.059080 | 0.027060 |
| 15 | >300 | 0.468494 | 0.059640 | 0.027430 |
| 16 | >300 | 0.466810 | 0.062980 | 0.027100 |
| 17 | >300 | 0.510701 | 0.065770 | 0.032770 |
| 18 | ausgelassen | 0.610406 | 0.072800 | 0.040860 |
| 19 | ausgelassen | 0.811687 | 0.087790 | 0.053260 |
| 20 | ausgelassen | 0.812551 | 0.118280 | 0.089470 |
| 21 | ausgelassen | >300 | 0.175610 | 0.128850 |
| 22 | ausgelassen | >300 | 0.290590 | 0.184310 |
| 23 | ausgelassen | >300 | 0.528350 | 0.366050 |
| 24 | ausgelassen | ausgelassen | 0.984260 | 0.560890 |
| 25 | ausgelassen | ausgelassen | 2.510000 | 0.945160 |
| 26 | ausgelassen | ausgelassen | 4.360000 | 2.310000 |
| 27 | ausgelassen | ausgelassen | 8.080000 | 4.020000 |
| 28 | ausgelassen | ausgelassen | 15.460000 | 8.230000 |
| 29 | ausgelassen | ausgelassen | 30.180000 | 17.520000 |
| 30 | ausgelassen | ausgelassen | 59.670000 | 30.760000 |
| 31 | ausgelassen | ausgelassen | 124.630000 | 46.230000 |
| 32 | ausgelassen | ausgelassen | 249.850000 | 87.160000 |

## Gemischte öffentliche CNFs

| Fall | Historisches Release, s | Kandidat, s | Kissat lokal, s | Faktor |
|---|---:|---:|---:|---:|
| f2_frobenius_n64 | 0.009221 | 0.005997 | 0.005164 | 0.861× |
| f2_frobenius_n256 | 0.471997 | 0.007069 | 0.267151 | 37.8× |
| f2_frobenius_n1024 | >30 | 0.011265 | 5.410316 | 480× |
| f2_frobenius_n4096 | >30 | 0.030118 | >30 | >996× |
| tseitin_exp_n60 | 0.008735 | 0.006017 | 0.110998 | 18.4× |
| tseitin_exp_n120 | >30 | 0.006565 | >30 | >4.57e+03× |
| tseitin_exp_n300 | >30 | 0.007451 | >30 | >4.03e+03× |
| tseitin_prism_n400 | 0.031803 | 0.008012 | 0.022576 | 2.82× |
| coupled_n128_d64 | 0.010726 | 0.009498 | 0.003741 | 0.394× |
| coupled_n256_d128 | 0.013867 | 0.013728 | 0.007070 | 0.515× |
| coupled_n512_d128 | 0.023853 | 0.025582 | 0.005843 | 0.228× |
| spn_unsat_n48_d24 | 0.046684 | 0.036287 | 0.051900 | 1.43× |
| spn_sat_n64_d32 | 0.045795 | 0.037015 | 0.142135 | 3.84× |
| spn_sat_n96_d48 | 0.933757 | 0.701375 | 0.613707 | 0.875× |
| spn_sat_n128_d64 | 17.580759 | 12.825443 | 8.165744 | 0.637× |
| factor_prime_28b_unsat | 0.012670 | 0.009500 | 0.036987 | 3.89× |
| factor_wallace_32b | 0.011769 | 0.009524 | 0.038818 | 4.08× |
| factor_wallace_36b | 0.016009 | 0.012608 | 0.041474 | 3.29× |
| factor_karatsuba_36b | 0.062046 | 0.047755 | 0.046579 | 0.975× |
| factor_wallace_40b | 0.401346 | 0.309607 | 1.362306 | 4.4× |
| sha256_16r_k32 | 0.083309 | 0.099915 | 0.015859 | 0.159× |
| sha256_17r_k16 | >30 | 0.061928 | 19.384940 | 313× |
| sha256_64r_k16_sat | >30 | 0.348127 | >30 | >86.2× |
| sha256_64r_k16_unsat | >30 | >30 | >30 | – |
| sha256_64r_k20_sat | >30 | 0.463050 | >30 | >64.8× |
| cec_adder_32b_rc_vs_ks | 0.087001 | 0.066820 | 0.049380 | 0.739× |
| cec_mult_6x6_arr_vs_wal | 0.251030 | 0.006802 | 0.210199 | 30.9× |
| cec_mult_8x8_arr_vs_wal | 9.856719 | 0.007623 | 4.643822 | 609× |
| php_9_8_unsat | 0.059487 | 0.049680 | 0.045574 | 0.917× |
| masked_mult_32b_xor16 | 0.010319 | 0.008420 | 0.028568 | 3.39× |
