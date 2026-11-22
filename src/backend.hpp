#pragma once

#include "dimacs.hpp"

#include <vector>

struct SolveResult {
    int status;
    std::vector<int> model;
    double load_seconds;
    double solve_seconds;
    double model_seconds;
};

SolveResult solve_cnf(const Cnf& original, const char* proof_path);
