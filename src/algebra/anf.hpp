#pragma once

#include "circuit/circuit.hpp"

#include <chrono>
#include <deque>
#include <istream>
#include <ostream>
#include <span>
#include <vector>

namespace anf {

using Variable = std::uint32_t;
using Monomial = std::vector<Variable>;
using Polynomial = std::vector<Monomial>;

struct TermOrder {
    bool operator()(const Monomial& a, const Monomial& b) const;
};

struct System {
    std::size_t variables = 0;
    std::vector<Polynomial> equations;
};

enum class Method { off, elimlin, xl2, xl3, gb_graded, gb_lex, factor };
enum class Rule { source, add, substitute, product_unit, multiply_var };
struct Factorization {
    std::size_t equation;
    Polynomial left, right;
};
struct Entry {
    Polynomial polynomial;
    Rule rule;
    std::size_t a = 0;
    std::size_t b = 0;
    Variable var = 0;
};

struct Limits {
    std::size_t rows = 4096;
    std::size_t terms = 80'000;
    std::size_t terms_per_row = 128;
    std::size_t maximum_degree = 4;
    std::size_t work = 600'000;
    std::size_t multiplications = 128;
    std::chrono::milliseconds time{40};
};

struct Trace {
    std::deque<Entry> rows;
    std::vector<std::size_t> facts;
    std::size_t source_count = 0;
    std::size_t stored_terms = 0;
    std::size_t substitutions = 0;
    std::size_t passes = 0;
    std::size_t multiplications = 0;
    std::size_t cones = 0;
    std::size_t forecast_bytes = 0;
    bool exhausted = false;
};

Polynomial canonical(Polynomial terms);
Polynomial add(const Polynomial& a, const Polynomial& b);
Polynomial multiply(const Polynomial& a, const Polynomial& b);
Polynomial substitute(const Polynomial& polynomial, Variable var, const Polynomial& replacement);
System read(std::istream& in);
void require_assumptions(System& original, std::span<const int> assumptions);
System from_circuit(const circuit::Graph& graph);
std::vector<Factorization> factor(const System& original);
circuit::Graph encode(const System& original, std::span<const Factorization> factors = {});
Trace derive(const System& original, Method method, const Limits& limits = {});
void append_facts(circuit::Graph& graph, const Trace& trace);
void write_trace(const Trace& trace, std::size_t base_nodes, circuit::Signal base_output, std::ostream& out);
void write_factors(std::span<const Factorization> factors, std::ostream& out);

}  // namespace anf
