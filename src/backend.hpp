#pragma once

#include "algebra/xor.hpp"

#include <string_view>
#include <vector>

struct SolveOptions {
    parity::Mode mode = parity::Mode::off;
    bool native = false;
    bool hybrid_proof = false;
    const char* proof = nullptr;
    std::string_view digest;
    std::vector<int> assumptions;
};

struct SolveResult {
    int status;
    std::vector<int> model;
    double algebra_seconds;
    double load_seconds;
    double solve_seconds;
    double model_seconds;
    parity::Stats xor_stats;
};

SolveResult solve_cnf(const Cnf& original, const SolveOptions& options);
