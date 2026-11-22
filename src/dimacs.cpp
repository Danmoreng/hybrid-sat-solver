#include "dimacs.hpp"

#include <charconv>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
bool space(char ch) {
    return ch == ' ' || (ch >= '\t' && ch <= '\r');
}

std::string_view next_token(std::string_view& line) {
    std::size_t first = 0;
    while (first < line.size() && space(line[first])) {
        ++first;
    }
    std::size_t end = first;
    while (end < line.size() && !space(line[end])) {
        ++end;
    }
    const auto token = line.substr(first, end - first);
    line.remove_prefix(end);
    return token;
}

int integer(std::string_view token) {
    int value;
    const auto [end, error] = std::from_chars(token.data(), token.data() + token.size(), value);
    if (error != std::errc{} || end != token.data() + token.size() || (value == 0 && token.front() == '-')) {
        throw std::runtime_error("invalid DIMACS integer: " + std::string(token));
    }
    return value;
}
}

Cnf read_dimacs(std::istream& input, bool native) {
    Cnf cnf;
    int declared_clauses = -1;
    int clauses = 0;
    bool xor_row = false;
    bool pending = false;
    std::string line;
    while (std::getline(input, line)) {
        std::string_view row(line);
        auto token = next_token(row);
        if (token.empty() || token.front() == 'c') {
            continue;
        }
        if (declared_clauses < 0) {
            const auto format = next_token(row);
            const auto variables = next_token(row);
            const auto count = next_token(row);
            if (token != "p" || format != "cnf" || variables.empty() || count.empty() ||
                !next_token(row).empty()) {
                throw std::runtime_error("expected 'p cnf <variables> <clauses>'");
            }
            cnf.variables = integer(variables);
            declared_clauses = integer(count);
            if (cnf.variables < 0 || cnf.variables == std::numeric_limits<int>::max() || declared_clauses < 0) {
                throw std::runtime_error("invalid DIMACS dimensions");
            }
            continue;
        }
        if (native && token == "x" && !pending && !xor_row) {
            xor_row = true;
            cnf.xors.emplace_back();
            token = next_token(row);
            if (token.empty()) {
                continue;
            }
        }
        do {
            const int literal = integer(token);
            if (clauses == declared_clauses || literal < -cnf.variables || literal > cnf.variables) {
                throw std::runtime_error("clause count or literal exceeds DIMACS header");
            }
            if (xor_row) {
                if (literal) {
                    cnf.xors.back().push_back(literal);
                }
            } else {
                cnf.literals.push_back(literal);
            }
            pending = literal != 0;
            if (!pending) {
                xor_row = false;
                ++clauses;
            }
            token = next_token(row);
        } while (!token.empty());
    }
    if (!input.eof() || declared_clauses < 0 || clauses != declared_clauses || pending || xor_row) {
        throw std::runtime_error("incomplete DIMACS input or clause count mismatch");
    }
    return cnf;
}
