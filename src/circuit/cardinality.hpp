#pragma once

#include "circuit/circuit.hpp"

#include <cstdint>
#include <istream>
#include <span>
#include <vector>

namespace cardinality {

enum class Encoding { sequential, totalizer, network, bdd, binary };
enum class Relation { at_most, at_least, equal };

struct Constraint {
    Relation relation;
    std::int64_t bound;
    std::vector<int> literals;
};

struct System {
    std::size_t variables;
    std::vector<Constraint> constraints;
};

System read(std::istream& in);
circuit::Graph encode(const System& system, Encoding method, std::span<const int> assumptions);

}  // namespace cardinality
