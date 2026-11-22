# Low-width dynamic programming

Test a forward Boolean dynamic program in increasing local-variable order. Keep only assignments of variables that still occur in a future row, and keep one predecessor per reachable state for lifting a SAT witness. Limit the live frontier to twelve variables and limit the forecast work across all parts. Try existing pure fragment solvers first and use ordinary symbolic or CDCL fallback if the bounds are exceeded.

Verify SAT on the original input. For UNSAT, bind the result to the exact compact component and independently check it by variable elimination in reverse order with bounded Boolean tables. Time the independent checker as part of the comparison.

Compare time-step and bit-plane orders on the same nonlinear state-transition constraints, reachable and unreachable endpoints, native parity, and a connected ordinary control. Seek 10% verified savings or additional solves on ordered instances, with neutral transitions to the fallback on unfavorable orders.
