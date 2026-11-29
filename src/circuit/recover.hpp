#pragma once

#include "circuit/circuit.hpp"

#include <string>
#include <string_view>

namespace parity { enum class AffineMode; }

namespace circuit {
enum class AffineSearchStop { hit, outside_scope, inconclusive, inconsistent, no_rank, coordinate_limit, work_limit, exhausted };
struct AffineSearchStats {
    AffineSearchStop stop = AffineSearchStop::outside_scope;
    std::size_t rank = 0, coordinates = 0, domain = 0, assignments = 0, nodes = 0;
    std::size_t parameterize_us = 0, rebuild_us = 0, enumerate_us = 0, reconstruct_us = 0;
};

std::optional<std::vector<int>> affine_witness(const Cnf& formula, std::span<const int> assumptions,
                                               parity::AffineMode mode, AffineSearchStats& stats);

enum class Recovery { off, word, wide, xor_gates, mux_gates, cone, large };
enum class RecoveryIndex { separate, shared, keyed, keyed_shared, compact, compact_support };
struct RecoveryPhases {
    std::size_t collect_us = 0, index_us = 0, and_orientation_us = 0;
    std::size_t triple_index_us = 0, combined_recognition_us = 0;
    std::size_t majority_us = 0, mux_us = 0, parity_index_us = 0, parity_orientation_us = 0;
    std::size_t cover_us = 0, order_us = 0, lift_us = 0, validate_us = 0;
    std::size_t orientation_attempts = 0;
    bool shared_index = false, keyed_sort = false, orientation_resolved = false;
};
struct RecoveryAudit {
    std::size_t defining_clauses = 0, missing_definitions = 0;
    std::size_t mux_consensus = 0;
    std::array<std::size_t, 6> remaining_by_width{};
};
struct RecoveryStats {
    std::size_t gates = 0, inputs = 0, batches = 0;
    std::size_t xor_gates = 0, mux_gates = 0, covered = 0, total = 0;
    std::size_t majority_gates = 0, driver_conflicts = 0, setup_us = 0, model_rejected = 0;
    PackedStats packed;
    std::vector<int> counter_variables;
    std::vector<int> interval_fixed_literals;
    RecoveryPhases phases;
    std::optional<RecoveryAudit> audit;
    double packed_seconds = 0;
    std::array<int, 2> cube_inputs{};
};

std::optional<std::vector<int>> recover_witness(const Cnf& formula, Recovery mode, RecoveryStats& stats,
                                                std::vector<int>* phases = nullptr, bool choose_cubes = false,
                                                bool adaptive_budget = false, const PackedPolicy& policy = {},
                                                RecoveryIndex index = RecoveryIndex::separate);
bool refute_cnf_miter(const Cnf& formula, const char* proof, std::string_view digest, std::ostream& diagnostics);

struct SharedCnf {
    Cnf formula;
    std::vector<int> aliases;
    std::string proof_prefix;
    std::size_t merged = 0, original_clauses = 0, loaded_clauses = 0;
    bool closed = false;
};

std::optional<SharedCnf> share_gates(const Cnf& formula, bool proof, bool compact, std::string_view digest);
void lift_shared_model(const Cnf& original, const SharedCnf& shared, std::vector<int>& model);
}  // namespace circuit
