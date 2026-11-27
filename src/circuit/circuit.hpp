#pragma once

#include "dimacs.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <istream>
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
enum class PackedLimit { legacy, larger, timed };
enum class PackedKernel { graph, compact, grouped, wide, wide_grouped, avx2, avx2_grouped };
enum class PackedOutput { off, propagate, mask, both };
struct PackedStats {
    std::size_t support = 0;
    std::size_t free_inputs = 0;
    std::size_t batches = 0;
    std::size_t words_per_batch = 0;
    std::size_t assignments = 0;
    std::size_t node_visits = 0;
    std::size_t scratch_slots = 0;
    double plan_seconds = 0;
    double evaluation_seconds = 0;
    bool avx2 = false;
    std::size_t propagated_inputs = 0, output_terms = 0, skipped_gates = 0;
    std::string_view stop;
};
std::optional<std::vector<int>> packed_witness(const Graph& query, std::span<const int> assumptions, PackedStats& stats,
                                               PackedLimit limit, PackedKernel kernel = PackedKernel::graph,
                                               PackedOutput output = PackedOutput::off);
Graph read_aiger(std::istream& stream, std::vector<Signal>* source_ids = nullptr);
void write_aig(const Graph& graph, std::ostream& out);
void write_view(const Graph& graph, std::ostream& out);
Graph query(const Graph& left, const Graph* right,
            std::span<const std::pair<std::size_t, bool>> expected, std::span<const int> assumptions);
Graph optimize(const Graph& graph, Mode mode, Stats& stats);
Cnf encode(const Graph& graph, bool assert_output);
void write_cnf(const Cnf& cnf, std::ostream& out);

constexpr std::size_t num_args(Op op) {
    return op == Op::input ? 0 : op == Op::select ? 3 : 2;
}

}  // namespace circuit
