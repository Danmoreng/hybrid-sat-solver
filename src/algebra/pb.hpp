#pragma once

#include "circuit/cardinality.hpp"

namespace pb {

using cardinality::Relation;
enum class Method { off, slack, carry };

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

struct Trace {
    std::vector<Step> steps;
    std::size_t work = 0;
    bool exhausted = false;

    bool contradiction() const { return !steps.empty() && steps.back().literal == 0; }
};

System read(std::istream& input);
void require_assumptions(const System& system, std::span<const int> assumptions);
Trace derive(const System& system, std::span<const int> assumptions, Method method);
void write_trace(const Trace& trace, std::ostream& output);
circuit::Graph encode(const System& system, std::span<const int> assumptions, const Trace& trace);

}  // namespace pb
