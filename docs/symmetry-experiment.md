# Certified signed swap symmetry

Test bounded detection of signed variable exchanges in plain CNF. Generate candidates with matching positive and negative occurrence counts. Check each permutation against the entire multiset of original clauses and scoped units. Use disjoint pairs so the permutations commute and the lexicographic predicates can be applied independently to a witness orbit.

Compare plain solving with the same backend after adding the verified symmetry predicates. Include symmetric guarded SAT and UNSAT cases, signed swaps, a broken twin with matching local counts, and ordinary controls. Verify every SAT model on the original. For UNSAT, independently verify the original permutations and scope, reconstruct the strengthened CNF and check the terminal proof.

Try at most sixteen exact candidates among at most 24 variables, retain up to eight disjoint pairs, and cap the source and solver work. Seek at least 10% savings including verification, and charge feature cost on every control.
