#pragma once

#include <istream>
#include <vector>

struct Cnf {
    int variables = 0;
    // A flat literal stream with a zero after every clause, including empty ones.
    std::vector<int> literals;
    std::vector<std::vector<int>> xors;
};

Cnf read_dimacs(std::istream& input, bool native = false);
