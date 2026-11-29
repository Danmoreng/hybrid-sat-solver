#pragma once

#include "backend.hpp"

#include <cstddef>
#include <iosfwd>

namespace decomposition {

enum class Mode { off, exact, symbolic, separator, cached, frontier, symmetry, abstraction, cubes, frontier_ordered, abstraction_incremental, abstraction_rebuild, cubes_incremental, cubes_rebuild, cached_normalized, conditioned_components, adaptive_cubes, deletion_backdoor };

struct Stats {
    std::size_t parts = 0;
    std::size_t two_sat = 0;
    std::size_t horn = 0;
    std::size_t affine = 0;
    std::size_t bdd = 0;
    std::size_t bdd_nodes = 0;
    std::size_t bdd_budget_stops = 0;
    std::size_t backend = 0;
    std::size_t certified_by_backend = 0;
    int separator = 0;
    std::size_t separator_candidates = 0;
    std::size_t conditioned_branches = 0;
    std::size_t cache_hits = 0;
    std::size_t cache_misses = 0;
    std::size_t cache_entries = 0;
    std::size_t cache_payload_bytes = 0;
    std::size_t conditioned_fixed = 0;
    std::size_t conditioned_initial_parts = 0;
    std::size_t conditioned_residual_parts = 0;
    std::size_t conditioned_work = 0;
    std::size_t conditioned_fallbacks = 0;
    std::size_t frontier = 0;
    std::size_t frontier_width = 0;
    std::size_t frontier_states = 0;
    std::size_t frontier_budget_stops = 0;
    std::size_t frontier_preflight_stops = 0;
    std::size_t frontier_orders = 0;
    std::size_t frontier_reordered = 0;
    std::size_t frontier_numeric_width = 0;
    std::size_t frontier_estimated_width = 0;
    std::size_t frontier_estimated_states = 0;
    std::size_t frontier_checker_estimate = 0;
    std::size_t frontier_order_us = 0;
    std::size_t symmetry_candidates = 0;
    std::size_t symmetry_pairs = 0;
    std::size_t abstraction_rounds = 0;
    std::size_t abstraction_rows = 0;
    std::size_t refinement_rows = 0;
    std::size_t abstraction_fallbacks = 0;
    std::size_t abstraction_sessions = 0;
    std::size_t abstraction_clauses_loaded = 0;
    std::size_t abstraction_certificate_replays = 0;
    int cube_first = 0, cube_second = 0;
    std::size_t cube_probes = 0;
    std::size_t cube_leaves = 0;
    std::size_t cube_fallbacks = 0;
    std::size_t cube_sessions = 0;
    std::size_t cube_replay_leaves = 0;
    std::size_t cube_reused_fallbacks = 0;
    std::size_t adaptive_nodes = 0;
    std::size_t adaptive_splits = 0;
    std::size_t adaptive_probes = 0;
    std::size_t adaptive_closed = 0;
    std::size_t adaptive_specialists = 0;
    std::size_t adaptive_packed = 0;
    std::size_t adaptive_replay = 0;
    std::size_t adaptive_work = 0;
    std::size_t adaptive_fallbacks = 0;
    std::size_t backdoor_nodes = 0;
    std::size_t backdoor_work = 0;
    std::size_t backdoor_class = 0;
    std::size_t backdoor_width = 0;
    std::size_t backdoor_leaves = 0;
    std::size_t backdoor_fallbacks = 0;
};

SolveResult solve(const Cnf& input, const SolveOptions& options, Mode mode, Stats& stats);
SolveResult solve_input_cubes(const Cnf& input, const SolveOptions& options,
                              std::array<int, 2> cuts, Stats& stats);
void log(std::ostream& output, const Stats& stats);

}  // namespace decomposition
