#pragma once

#include "circuit/circuit.hpp"

#include <compare>
#include <istream>
#include <ostream>
#include <span>
#include <vector>

namespace xnf {

struct Atom {
    std::vector<int> variables;
    bool rhs;
    auto operator<=>(const Atom&) const = default;
};

using Clause = std::vector<Atom>;

struct System {
    int variables = 0;
    std::vector<Clause> clauses;
};

struct Step {
    std::size_t left, right, left_atom, right_atom;
    Clause resolvent;
};

enum class Mode { separate, shared, resolve };

System read(std::istream& in);
void require_assumptions(System& formula, std::span<const int> assumptions);
std::vector<Step> resolve(const System& formula);
void write_trace(std::span<const Step> trace, std::ostream& out);
circuit::Graph encode(const System& formula, Mode mode, std::span<const Step> trace);

}  // namespace xnf
