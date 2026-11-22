# Small unsigned multiplier verification

Test whether eliminating gate variables from the weighted output polynomial saves work compared with a certified SAT miter. Work modulo the full output range. Full-width unsigned products fit that range, and Boolean monomials are square-free. Gate order is reverse topological so equal terms can cancel before the next substitution.

Compare row-wise ripple and carry-save multipliers with a structurally different SAT reference on each input. Include a flipped output and a mutation activated only by the largest operand pair. Independently check equivalence by evaluating the original AIG on every input in packed bit planes and comparing with ordinary integer multiplication. Check counterexamples against the original on a single assignment. Time certification separately and report combined cost.

Cap the source at 1 MiB, 2,048 ANDs and eight input bits per operand. Allow at most 1,000,000 polynomial contributions and 32,768 live terms. Enforce a two-second solver process limit on CPU 3. Seek at least 10% combined savings for equivalent cases that both methods verify, retaining the experimental path if the gain is specific to these small widths. Scope is the explicit full unsigned interface, with each operand and the output ordered least-significant bit first.

The polynomial specification follows [Kaufmann, Biere and Kauers](https://fmv.jku.at/papers/KaufmannBiereKauers-Vampire19.pdf). The pilot uses bounded gate substitution over the original circuit.
