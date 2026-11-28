#pragma once

#include "dimacs.hpp"

#include <array>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <istream>
#include <limits>
#include <ostream>
#include <optional>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

namespace circuit {

using Signal = std::uint32_t;
enum class Op { input, conjunction, parity, select };
enum class Mode { off, hash, rewrite, sweep };

struct Gate {
    Op op;
    std::array<Signal, 3> args{};
};

struct Graph {
    std::vector<Gate> nodes{{Op::input}};  // Node zero represents false.
    std::size_t inputs = 0;
    std::vector<Signal> outputs;

    explicit Graph(std::size_t inputs = 0);
    Signal add(Op op, Signal a, Signal b, Signal c = 0);
};

struct Stats {
    std::size_t source_nodes = 0;
    std::size_t live_nodes = 0;
    std::size_t xor_nodes = 0;
    std::size_t ite_nodes = 0;
    std::size_t small_cuts = 0;
    std::size_t equivalences = 0;
    std::size_t sweep_candidates = 0;
    std::size_t sweep_merges = 0;
    std::size_t sweep_counterexamples = 0;
    std::size_t sweep_unknown = 0;
};

inline std::uint64_t evaluate_gate(Op op, std::uint64_t a, std::uint64_t b, std::uint64_t c) {
    return op == Op::conjunction ? a & b : op == Op::parity ? a ^ b : (a & b) | (~a & c);
}

std::optional<std::vector<int>> packed_witness(const Graph& query, std::span<const int> assumptions, std::size_t& batches,
                                               bool wide = false);
enum class PackedLimit { legacy, larger, timed, adaptive };
enum class PackedKernel { graph, compact, grouped, wide, wide_grouped, avx2, avx2_grouped, avx512, avx512_grouped,
                          avx512_ternary_grouped, avx512vl_ternary_grouped, adaptive };
inline constexpr std::array packed_kernel_names{"graph", "compact", "grouped", "wide", "wide-grouped", "avx2",
                                                 "avx2-grouped", "avx512", "avx512-grouped", "avx512-ternary-grouped",
                                                 "avx512vl-ternary-grouped", "adaptive"};
struct PackedInterval {
    std::size_t begin, count;
};
enum class PackedFusion { off, majority, parity3, both, select, lut3 };
enum class PackedCodegen { off, automatic, avx2, avx512 };
enum class PackedOrder { automatic, grouped, source, locality, reuse };
inline constexpr std::array packed_order_names{"auto", "grouped", "source", "locality", "reuse"};
enum class PackedSearchOrder { ascending, bit_reversed };
inline constexpr std::array packed_search_order_names{"ascending", "bit-reversed"};

struct RecoveredTernary {
    Signal output;
    std::array<Signal, 3> pins;
    PackedFusion operation;
};

enum class PackedLoop { automatic, original, incremental, batched };
enum class PackedCutPlanner { rows, lookup, bounded };
enum class AigLutMode { off, count, select, ternary };

struct PackedPolicy {
    static constexpr std::size_t size_bits = std::numeric_limits<std::size_t>::digits;
    static constexpr std::size_t supported_free_inputs = size_bits > 32 ? 32 : size_bits - 1;
    static constexpr std::size_t min_budget_ms = 200;
    static constexpr std::size_t default_budget_ms = 900;
    static constexpr std::size_t supported_budget_ms = 285'000;
    std::optional<std::size_t> max_free_inputs;
    std::optional<std::size_t> max_budget_ms;
    std::optional<PackedKernel> recovery_kernel;
    std::optional<PackedInterval> interval;
    std::optional<std::chrono::steady_clock::time_point> search_deadline;
    std::optional<std::chrono::steady_clock::time_point> frontier_deadline;
    PackedFusion fusion = PackedFusion::off;
    PackedFusion aig_fusion = PackedFusion::off;
    PackedCodegen codegen = PackedCodegen::off;
    PackedOrder order = PackedOrder::automatic;
    PackedSearchOrder search_order = PackedSearchOrder::ascending;
    bool interval_production_policy = false;
    bool early_aig_codegen = false;
    bool codegen_forward = false;
    std::optional<std::size_t> codegen_residents;
    std::optional<std::size_t> codegen_bases;
    bool lowest_scratch_slot = false;
    bool pin_recovered_inputs = true;
    bool audit_recovered_clauses = false;
    PackedLoop loop = PackedLoop::automatic;
    bool profile_loop = false;
    PackedCutPlanner cut_planner = PackedCutPlanner::lookup;
    bool profile_cuts = false;
    AigLutMode aig_luts = AigLutMode::off;
    bool fixed_budget = false;
    bool progress = false;
    bool disable_avx512 = false;
    bool fold_parity = false;
    bool ryzen_profile = false;
};
struct Avx512CodegenStats {
    std::size_t loads = 0, stores = 0, copies = 0, folded = 0;
    std::size_t final_stores = 0, disp8 = 0, disp32 = 0, spills = 0, peak_residents = 0, bases = 0;
};
struct PackedStats {
    std::size_t support = 0;
    std::size_t free_inputs = 0;
    std::size_t fixed_inputs = 0;
    std::size_t deadline_checks = 0, loop_timing_samples = 0;
    std::uint64_t input_update_ns = 0, deadline_read_ns = 0;
    std::size_t max_free_inputs = 0;
    std::size_t batches = 0;
    std::size_t words_per_batch = 0;
    std::size_t assignments = 0;
    std::uint64_t node_visits = 0;
    std::size_t scratch_slots = 0, scratch_mod64 = 0;
    std::size_t plan_gates = 0, fused_majority = 0, fused_parity3 = 0;
    std::size_t aig_majority_cuts = 0, aig_parity_cuts = 0, aig_select_cuts = 0, aig_removed_gates = 0;
    double aig_cut_seconds = 0;
    std::size_t aig_extra_lut_removed = 0, aig_extra_lut_pairs = 0, aig_extra_select_removed = 0;
    std::size_t aig_luts_applied = 0;
    std::size_t aig_cut_bound_skips = 0, aig_lift_calls = 0, aig_savings_calls = 0;
    std::uint64_t aig_lift_sample_ns = 0, aig_savings_sample_ns = 0;
    std::size_t generated_bytes = 0;
    std::size_t forward_loads = 0, forward_stores = 0;
    Avx512CodegenStats avx512_codegen;
    std::array<std::size_t, 3> reuse_distance{};
    double codegen_seconds = 0;
    double plan_seconds = 0;
    double evaluation_seconds = 0;
    PackedKernel requested_kernel = PackedKernel::graph;
    std::optional<PackedKernel> executed_kernel;
    bool isa_fallback = false;
    bool avx2 = false;
    bool avx512 = false;
    bool folded_parity = false;
    std::size_t interval_hits = 0;
    std::uint64_t interval_checksum = 0xcbf29ce484222325ULL;
    std::vector<std::size_t> counter_inputs;
    PackedSearchOrder search_order = PackedSearchOrder::ascending;
    PackedOrder gate_schedule = PackedOrder::source;
    std::optional<std::size_t> witness_counter;
    double forecast_seconds = 0, sampled_assignments_per_second = 0;
    std::size_t budget_ms = 0;
    std::size_t budget_limit_ms = 0;
    bool frontier_budget = false;
    std::string_view stop;
};
bool packed_avx512_codegen_available();
std::optional<std::vector<int>> packed_witness(const Graph& query, std::span<const int> assumptions, PackedStats& stats,
                                               PackedLimit limit, PackedKernel kernel = PackedKernel::graph,
                                               const PackedPolicy& policy = {},
                                               std::span<const RecoveredTernary> ternary = {});
Graph read_aiger(std::istream& stream, std::vector<Signal>* source_ids = nullptr);
void write_aig(const Graph& graph, std::ostream& out);
void write_view(const Graph& graph, std::ostream& out);
Graph query(const Graph& left, const Graph* right,
            std::span<const std::pair<std::size_t, bool>> expected, std::span<const int> assumptions);
Graph optimize(const Graph& graph, Mode mode, Stats& stats);
std::vector<bool> input_support(const Graph& graph, std::size_t* live_gates = nullptr);
struct CnfDimensions {
    int variables = 0;
    std::size_t clauses = 0;
};
Cnf encode(const Graph& graph, bool assert_output);
CnfDimensions encoded_dimensions(const Graph& graph, bool assert_output);
void write_cnf(const Cnf& cnf, std::ostream& out);

constexpr std::size_t num_args(Op op) {
    return op == Op::input ? 0 : op == Op::select ? 3 : 2;
}

}  // namespace circuit
