# Local Gröbner comparison on substitution and arithmetic cones

Test whether bounded Gröbner reductions close small nonlinear cones faster than flat ANF, ElimLin or XL. Use a fixed native-XOR backend across the C++ candidates. Compare graded and lexicographic native strategies, plus pinned Bosphorus degree-bounded lexicographic, BRiAl, F4 and F5 settings as external references. The latter share their local support, equation and step bounds.

Compare input-first and output-first ordering on the same four-bit bijection relation. Include a five-bit relation that exceeds the native whole-cone support ceiling and an exact six-input multiplication cone with reachable and unreachable outputs. Include an affine control. Generate the Boolean functions from independent permutations and integer products and derive regular ANF rows by the Boolean Möbius transform.

Use three repetitions per case on CPU 3 with a two-second solver cap and independently check every native trace, witness and UNSAT proof. For Bosphorus, validate each source SAT witness and log UNSAT answers in the distinct uncertified lane. A new native Gröbner kernel is warranted only if an external variant repeatedly solves cases that certified native modes miss or demonstrates a clear runtime gap on both nonlinear families.
