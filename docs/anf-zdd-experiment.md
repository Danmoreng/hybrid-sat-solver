# ANF storage with zero-suppressed decision diagrams

Test whether a shared ZDD reduces arithmetic and retained storage when ANF terms share subfamilies. Compare the same sequence of polynomial additions and Boolean multiplications with explicit monomial sets. Run interleaved and grouped variable orders on the same factored products and include sparse nonlinear control rows from the M7 generator with fresh seeds.

The timing includes creating the stores and performing the same operations in each representation. Validate results afterward against a separately materialized coefficient set for every retained result. Cap the process wall time, address space, number of explicit monomials, ZDD nodes and cache entries. Test a representation change in the solver only if the measurements show a net gain on sparse ANF rows or a frequent structured workload.

The zero-suppressed representation follows the [PolyBoRi Boolean-polynomial documentation](https://doc.sagemath.org/html/en/reference/polynomial_rings/sage/rings/polynomial/pbori/pbori.html).
