# Exact full-adder carry experiment

Recognize a signed weighted equality with four distinct unit terms, one distinct weight-two term and bound three. This is the exact full-adder relation after complementing the sum and carry outputs. Run the existing slack pass first, then enumerate all 32 local assignments of eligible rows subject to the proved facts and assumptions. Learn only original-row binary clauses covering unsupported pairs. A row with no feasible assignment produces a contradiction. Preserve the complete original encoding.

The checker enumerates an independent truth table from the signed weighted input for every carry trace step. Compare slack alone, slack plus carry, and the pinned bit-vector source reference. Use scoped adder chains and linked carry equalities with both outcomes. Keep the experiment opt-in if the simpler solver already handles the added structure within measurement noise or if extra clauses increase end-to-end work.
