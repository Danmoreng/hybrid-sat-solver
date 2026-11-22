# Failed-literal probing ablation

Use the pinned backend's existing failed-literal probing. Compare its default schedule, disabled probing and a larger relative work allowance. Preserve other solver settings and check every returned witness or DRAT proof independently.

Exercise conditional implication chains where setting one literal true yields a unit-propagation contradiction, and use both reachable and unreachable aggregate constraints. Include an ordinary pigeonhole contradiction and a planted SAT control. Keep a separate probing change only if it produces repeatable gains beyond the existing default schedule at the same two-second budget.
