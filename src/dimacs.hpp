#pragma once

#include <istream>
#include <span>
#include <string>
#include <string_view>
#include <vector>

struct Cnf {
    int variables = 0;
    // A flat literal stream with a zero after every clause, including empty ones.
    std::vector<int> literals;
    std::vector<std::vector<int>> xors;
};

Cnf read_dimacs(std::istream& input, bool native = false, bool reserve_literals = false);
Cnf read_dimacs(std::string_view input, bool native = false, bool reserve_literals = false);
std::string read_dimacs_snapshot(std::istream& input);
bool satisfies_cnf(const Cnf& formula, std::span<const int> model);
