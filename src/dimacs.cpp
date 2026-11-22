#include "dimacs.hpp"

#include <charconv>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
int integer(std::string_view token) {
    int value;
    const auto [end, error] = std::from_chars(token.data(), token.data() + token.size(), value);
    if (error != std::errc{} || end != token.data() + token.size() || (value == 0 && token.front() == '-')) {
        throw std::runtime_error("invalid DIMACS integer: " + std::string(token));
    }
    return value;
}
}

Cnf read_dimacs(std::istream& input) {
    Cnf cnf;
    int declared_clauses = -1;
    int clauses = 0;
    std::string line;
    while (std::getline(input, line)) {
        std::istringstream row(line);
        std::string token;
        if (!(row >> token) || token.front() == 'c') {
            continue;
        }
        if (declared_clauses < 0) {
            std::string format, variables, count, extra;
            if (token != "p" || !(row >> format >> variables >> count) || format != "cnf" || row >> extra) {
                throw std::runtime_error("expected 'p cnf <variables> <clauses>'");
            }
            cnf.variables = integer(variables);
            declared_clauses = integer(count);
            if (cnf.variables < 0 || cnf.variables == std::numeric_limits<int>::max() || declared_clauses < 0) {
                throw std::runtime_error("invalid DIMACS dimensions");
            }
            continue;
        }
        do {
            const int literal = integer(token);
            if (clauses == declared_clauses || literal < -cnf.variables || literal > cnf.variables) {
                throw std::runtime_error("clause count or literal exceeds DIMACS header");
            }
            cnf.literals.push_back(literal);
            if (literal == 0) {
                ++clauses;
            }
        } while (row >> token);
    }
    if (!input.eof() || declared_clauses < 0 || clauses != declared_clauses) {
        throw std::runtime_error("incomplete DIMACS input or clause count mismatch");
    }
    return cnf;
}
