# Small-support Walsh projection

Test whether extracting a marginal from a Walsh spectrum helps a small exact interface calculation. Start each implementation with the same packed Boolean truth table. Compare direct counting, intersection with packed assignment masks and the integer Walsh transform followed by a restricted inverse transform. Retain the count of assignments for every interface value.

Use affine, mixed and unstructured truth tables on 8–14 variables with three or four interface bits. Validate all counts independently via a byte-based scalar oracle. Time the conversion and kernel together. A spectral implementation is worthwhile here only if the complete exact operation beats the simpler packed calculation on a structured case.
