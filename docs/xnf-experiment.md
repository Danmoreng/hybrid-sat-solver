# Certified disjunctions of Boolean parity equations

Compare exact per-occurrence reification, shared parity definitions and a bounded complementary-parity resolution pass on native XNF. All three retain the original disjunctions and use the same complete solver and proof backend. The shared encoder represents both signs of a parity by one definition. The resolver can combine clauses containing opposite signs of the same parity atom and records both parents.

Independently parse the original XNF, replay any resolution steps, reconstruct the emitted Boolean definitions and check the CNF and terminal proof. Verify SAT against the original parity disjunctions. Compare with pinned Xorcle and its distinct LRUP parity checker on exactly the same source bytes.

Use repeated wide atoms, compact disjunction chains whose final fact is short, scoped cases and mixed and ordinary controls. Require at least 10% verified time savings or additional verified solves on a structured family. Report reuse and proof overhead and leave bounded learning explicit. The reference implementation and proof system are described by [Beame and Sun](https://doi.org/10.4230/LIPIcs.SAT.2026.5).
