#pragma once

#include "algebra/xor.hpp"

#include <cstdint>
#include <iosfwd>
#include <memory>
#include <optional>
#include <string_view>
#include <vector>

enum class ChronologicalBacktracking { compatible, off, backend };
enum class LocalSearch { backend, disabled, initial_small, initial_large, adaptive, four_walk, four_phases, four_resume };

struct NativeAffineCache {
    int variables = 0;
    std::vector<parity::Equation> ordered_rows;
    std::unique_ptr<parity::AffineSession> session;
};

struct SolveOptions {
    parity::Mode mode = parity::Mode::off;
    parity::ExtractIndex extract_index = parity::ExtractIndex::flat;
    parity::AffineMode affine = parity::AffineMode::off;
    bool affine_decision = false;
    bool affine_certificate = false;
    NativeAffineCache* affine_cache = nullptr;
    ChronologicalBacktracking chronological = ChronologicalBacktracking::compatible;
    bool native = false;
    bool hybrid_proof = false;
    bool binary_xor_proof = false;
    bool split_xor_root = false;
    bool degree_two = false;
    bool bounded_walk = false;
    bool algebraic_branching = false;
    parity::Observation xor_observation = parity::Observation::all;
    std::int64_t conflict_limit = 0;
    std::optional<LocalSearch> local_search;
    const char* proof = nullptr;
    std::string_view digest;
    std::string_view drat_prefix;
    std::span<const int> recovery_phases;
    std::vector<int> assumptions;
    std::ostream* backend_trace = nullptr;
    std::ostream* xor_component_trace = nullptr;

    bool disable_chronological_backtracking() const {
        return parity::uses_trail(mode) ||
               chronological == ChronologicalBacktracking::off ||
               (chronological == ChronologicalBacktracking::compatible && hybrid_proof);
    }
};

struct SearchStats {
    std::int64_t conflicts = 0, decisions = 0, propagations = 0, ticks = 0;
    int initial_walk_ticks = 0;
    std::size_t walk_work = 0, walk_initial = 0, walk_best = 0;
    std::int64_t seed_conflicts = 0;
    std::size_t backend_constructions = 0, backend_queries = 0;

    SearchStats& operator+=(const SearchStats& other);
};

struct SolveResult {
    int status;
    std::vector<int> model;
    double algebra_seconds;
    double load_seconds;
    double solve_seconds;
    double model_seconds;
    parity::Stats xor_stats;
    SearchStats search{};
    double proof_close_seconds = 0;
};

void log_search_stats(std::ostream& out, const SearchStats& stats);

SolveResult solve_cnf(const Cnf& original, const SolveOptions& options);

// A monotone plain-CNF solver. Any proof of a scoped result is produced by a separate certified solve.
class PlainCnfSession {
public:
    PlainCnfSession(int variables, std::span<const int> base_assumptions, bool disable_chrono, bool disable_walk,
                    std::ostream* trace = nullptr);
    ~PlainCnfSession();

    void add_clauses(std::span<const int> clauses);
    SolveResult query(std::span<const int> assumptions, std::int64_t conflict_limit,
                      std::vector<int>* failed_assumptions = nullptr);

private:
    struct State;
    std::unique_ptr<State> state_;
};
