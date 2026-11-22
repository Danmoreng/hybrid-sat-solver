# Small-interface projection and local interpolants

Given a prefix of original clauses and the remaining clauses, derive the exact Boolean relation on their common variables. Evaluate the bounded prefix over packed assignments. Keep a representative prefix witness for each feasible interface value. The exact relation serves as an interpolant by admitting every prefix model and by excluding infeasible interface assignments.

Check each admitted interface branch on the remaining clauses. Lift any SAT model with its prefix witness and verify the original formula. For UNSAT, independently enumerate the small prefix to certify which interface assignments remain and check a terminal proof for every admitted branch. The proof is tied to original bytes and the exact partition.

Compare flat solving, four-cube lookahead and annotated projection on two-switch guarded cases. Include one and two feasible assignments, SAT and UNSAT, and a contradictory small side. Charge annotation reading, packed evaluation, conditioning and proof output. Seek 10% verified savings against flat and record whether projection can also beat the existing four-cube method.
