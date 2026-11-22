#pragma once

#include <istream>
#include <string>
#include <string_view>
#include <vector>

struct Cnf {
    int variables = 0;
    // A flat literal stream with a zero after every clause, including empty ones.
    std::vector<int> literals;
    std::vector<std::vector<int>> xors;
};

Cnf read_dimacs(std::istream& input, bool native = false);
Cnf read_dimacs(std::string_view input, bool native = false);
std::string read_dimacs_snapshot(std::istream& input);
