# Batched GPU feasibility for packed XOR row updates

Compare one elimination update on independent 256-row matrices. Each row carries four coefficient words, four origin words and its Boolean right-hand side. The CPU uses a single pinned host core. On the available GTX 1070, measure the same update with device-resident data and with upload and result download. Exclude device allocation from repeated operations and report the one-time allocation separately.

Validate every CPU and GPU result against an independent bit-level oracle, including untouched rows and origins. Compare batches of 1, 16, 128 and 1,024 matrices. Consider integration only if transfer-inclusive latency wins at a batch size supported by the solver's existing workloads.
