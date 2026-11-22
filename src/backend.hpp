#pragma once

#include "algebra/xor.hpp"

#include <cstdint>
#include <string_view>
#include <vector>

enum class ChronologicalBacktracking { compatible, off, backend };

struct SolveOptions {
    parity::Mode mode = parity::Mode::off;
    ChronologicalBacktracking chronological = ChronologicalBacktracking::compatible;
    bool native = false;
    bool hybrid_proof = false;
    bool binary_xor_proof = false;
    bool split_xor_root = false;
    bool algebraic_branching = false;
    std::int64_t conflict_limit = 0;
    const char* proof = nullptr;
    std::string_view digest;
    std::vector<int> assumptions;

    bool disable_chronological_backtracking() const {
        return parity::uses_trail(mode) ||
               chronological == ChronologicalBacktracking::off ||
               (chronological == ChronologicalBacktracking::compatible && hybrid_proof);
    }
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
