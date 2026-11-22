#pragma once

#include "dimacs.hpp"

// Detect a rectangular set of disjoint demands sharing fewer unit-capacity groups.
// On success write a binary DRAT refutation when a proof path was supplied.
bool refute_counting(const Cnf& formula, const char* proof_path, double* proof_close_seconds = nullptr);
