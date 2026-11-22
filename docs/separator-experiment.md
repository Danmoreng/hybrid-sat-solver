# Bounded separator conditioning

Test one free original variable whose removal separates a connected source hypergraph. Examine at most eight high-incidence candidates. Require two nontrivial residual groups and a substantial reduction in the largest group. Condition both values as needed, simplify signed CNF and XOR rows under the exact assignment, and use the existing component solver on each residual. Verify lifted SAT models against the original query.

For UNSAT, require proof coverage of both values. An independent checker binds the certificate to the original bytes and scope, reconstructs each canonical residual and verifies both terminal or component proofs. Include source assumptions, native parity, a nonseparating CNF, a disjoint control and guarded SAT and UNSAT XOR cases.

Compare one-core flat maintained XOR, symbolic components and separator conditioning under the same backend settings and per-instance solve budget. Seek additional certified solves or at least 10% net verified savings on guarded instances. Measure feature extraction and regular controls before considering automatic activation.
