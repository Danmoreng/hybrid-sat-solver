#pragma once

#include "circuit/circuit.hpp"

#include <string>
#include <string_view>

namespace circuit {
enum class Recovery { off, word, wide };
struct RecoveryStats {
    std::size_t gates = 0, inputs = 0, batches = 0;
};

std::optional<std::vector<int>> recover_witness(const Cnf& formula, Recovery mode, RecoveryStats& stats);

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
