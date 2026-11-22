# Bounded ANF factorization

Recognize quadratic ANF rows that are products of two affine polynomials with disjoint support. Recover candidate supports from the quadratic terms of the canonical original row, then multiply the candidates and require exact equality. Encode a zero product as the disjunction of the two zero-factor cases. The rest of the query is encoded as before.

Compare flat ANF, ElimLin, degree-three XL and factorization with the same maintained XOR backend and certificate format. Use rectangular products with both parities forced true for UNSAT and one forced false for SAT. Include incomplete rectangles, affine rows and mixed-degree systems as controls. Independently check the factor product, both cases of the disjunction and the terminal certificate or original witness.

Scan up to 4,096 rows and 100,000 source terms and accept at most 32 variables per factor. Run four repetitions per input and profile on CPU 3 with a two-second solver limit. Look for 10% solver-plus-checker savings or additional certified solves on rectangular cases and report overhead on nonfactoring controls. Retain the explicit flag until broader data supports automatic selection.
