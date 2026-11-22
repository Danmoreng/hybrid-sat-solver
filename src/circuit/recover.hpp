#pragma once

#include "circuit/circuit.hpp"

namespace circuit {
enum class Recovery { off, word, wide };
struct RecoveryStats {
    std::size_t gates = 0, inputs = 0, batches = 0;
};

std::optional<std::vector<int>> recover_witness(const Cnf& formula, Recovery mode, RecoveryStats& stats);
}  // namespace circuit
