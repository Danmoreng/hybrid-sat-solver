# M7 bounded nonlinear consequence experiments

Measure whether degree-two or degree-three XL and local S-polynomial reduction pay for their preprocessing on small nonlinear cones. Compare against ElimLin with the same complete CNF encoding and GF(2) setting. Separate graded and lexicographic leading terms. Include the pinned Bosphorus local Gröbner engines as separately labeled runtime references.

Limit cones to twelve variables and sixteen source rows. Limit expansion to 128 variable multiplications, a 64 MiB forecast, the existing recorded row and term budgets, and 40 milliseconds across the algebra stage. Replay multiplication and subsequent row combinations on the original Boolean constraints. Only degree-one consequences are added to the unchanged source encoding. Stop the scheduled comparisons within 900 solver core-seconds. Apply the existing 10% validated target-family gate and keep unsuccessful profiles experimental.
