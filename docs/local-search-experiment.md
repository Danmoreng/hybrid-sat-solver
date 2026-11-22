# Bounded initial stochastic local search

Try the pinned CaDiCaL DDFW walker for one initial round before ordinary CDCL. Compare two initial walk budgets, the default backend schedule, and disabling backend walks entirely. Use the same solver seed, preprocessing, chronological mode and certificate path in all profiles. Leave the complete backend available when an initial walk finds no witness.

Use several planted SAT sizes and seeds, ordinary CNF contradictions and a small controlled case. Measure full solver time and verification time as well as CDCL decisions, conflicts and search ticks. Independently validate each complete model on the original or check the terminal DRAT proof. Seek at least 10% verified savings or additional certified solves on a SAT family with bounded overhead on the UNSAT controls.
