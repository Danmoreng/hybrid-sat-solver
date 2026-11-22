#pragma once

#include "circuit/cardinality.hpp"
#include <optional>

namespace pb {

using cardinality::Relation;
enum class Method { off, slack, carry, cuts };

struct Term {
    int literal;
    std::uint64_t weight;
};

struct Constraint {
    Relation relation;
    std::int64_t bound;
    std::vector<Term> terms;
    std::uint64_t total = 0;
};

struct System {
    std::size_t variables = 0;
    std::vector<Constraint> constraints;
};

struct Step {
    std::size_t row;
    int literal;
    int other = 0;
    bool carry = false;
};

struct Cut {
    std::size_t left;
    std::size_t right;
    bool left_upper;
    bool right_upper;
};

struct Trace {
    std::vector<Step> steps;
    std::optional<Cut> cut;
    std::size_t work = 0;
    std::size_t cut_pairs = 0;
    std::size_t overflow_skips = 0;
    bool exhausted = false;

    bool contradiction() const { return cut.has_value() || (!steps.empty() && steps.back().literal == 0); }
};

System read(std::istream& input);
void require_assumptions(const System& system, std::span<const int> assumptions);
Trace derive(const System& system, std::span<const int> assumptions, Method method);
void write_trace(const Trace& trace, std::ostream& output);
circuit::Graph encode(const System& system, std::span<const int> assumptions, const Trace& trace);

}  // namespace pb
