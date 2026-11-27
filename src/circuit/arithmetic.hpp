#pragma once

#include "circuit/circuit.hpp"

namespace circuit {

enum class ArithmeticKind { multiply, add };

struct CarryStep {
    std::array<Signal, 3> inputs;
    Signal sum, carry;
};

struct ArithmeticProof {
    ArithmeticKind kind;
    std::size_t width;
    std::array<std::vector<CarryStep>, 2> steps;
};

std::optional<ArithmeticProof> arithmetic_miter(const Graph& left, const Graph& right);
std::vector<CarryStep> reduce_weighted(std::span<const CarryStep> candidates, std::span<std::uint64_t> weights,
                                       std::uint64_t mask);

}  // namespace circuit
