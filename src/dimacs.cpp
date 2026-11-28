#include "dimacs.hpp"

#include <algorithm>
#include <array>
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

Cnf parse_dimacs(const auto& line_reader, bool native, bool reserve_literals) {
    Cnf cnf;
    int declared_clauses = -1;
    int clauses = 0;
    bool xor_row = false;
    bool pending = false;
    std::string_view row;
    while (line_reader(row)) {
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
            if (reserve_literals) {
                // A clause declaration is untrusted. Limit the optimistic reservation to 8 MiB.
                constexpr std::size_t literals_per_clause = 5, cap = 2'000'000;
                cnf.literals.reserve(literals_per_clause *
                    std::min(static_cast<std::size_t>(declared_clauses), cap / literals_per_clause));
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
    if (declared_clauses < 0 || clauses != declared_clauses || pending || xor_row) {
        throw std::runtime_error("incomplete DIMACS input or clause count mismatch");
    }
    return cnf;
}
}  // namespace

Cnf read_dimacs(std::istream& input, bool native, bool reserve_literals) {
    std::string line;
    auto result = parse_dimacs([&](std::string_view& row) {
        if (!std::getline(input, line)) {
            return false;
        }
        row = line;
        return true;
    }, native, reserve_literals);
    if (!input.eof() || input.bad()) {
        throw std::runtime_error("could not read DIMACS input");
    }
    return result;
}

Cnf read_dimacs(std::string_view input, bool native, bool reserve_literals) {
    return parse_dimacs([&](std::string_view& row) {
        if (input.empty()) {
            return false;
        }
        const auto end = input.find('\n');
        row = input.substr(0, end);
        input.remove_prefix(end == std::string_view::npos ? input.size() : end + 1);
        return true;
    }, native, reserve_literals);
}

std::string read_dimacs_snapshot(std::istream& input) {
    std::array<char, 64 * 1024> block;
    std::string bytes;
    do {
        input.read(block.data(), block.size());
        bytes.append(block.data(), static_cast<std::size_t>(input.gcount()));
    } while (input);
    if (!input.eof() || input.bad()) {
        throw std::runtime_error("could not read DIMACS input");
    }
    return bytes;
}

bool satisfies_cnf(const Cnf& formula, std::span<const int> model) {
    if (model.size() != static_cast<std::size_t>(formula.variables)) return false;
    bool satisfied = false;
    for (const int literal : formula.literals) {
        if (literal) {
            const auto variable = literal > 0 ? literal : -literal;
            satisfied |= model[variable - 1] == literal;
        } else {
            if (!satisfied) return false;
            satisfied = false;
        }
    }
    return true;
}
