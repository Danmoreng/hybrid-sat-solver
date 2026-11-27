#pragma once

#include "circuit/circuit.hpp"

#include <string>
#include <string_view>

namespace circuit {
enum class Recovery { off, word, wide, xor_gates, mux_gates, cone, large };
struct RecoveryStats {
    std::size_t gates = 0, inputs = 0, batches = 0;
    std::size_t xor_gates = 0, mux_gates = 0, covered = 0, total = 0;
    std::size_t majority_gates = 0, driver_conflicts = 0, setup_us = 0, model_rejected = 0;
    std::size_t budget_ms = 0, forecast_us = 0;
    std::array<int, 2> cube_inputs{};
};

std::optional<std::vector<int>> recover_witness(const Cnf& formula, Recovery mode, RecoveryStats& stats,
                                                std::vector<int>* phases = nullptr, bool choose_cubes = false,
                                                bool adaptive_budget = false);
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
