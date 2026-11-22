#include "dimacs.hpp"
#include "input_digest.hpp"

#include <algorithm>
#include <array>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <numeric>
#include <span>
#include <sstream>
#include <stdexcept>
#include <unordered_set>

namespace {
using Clause = std::array<int, 3>;

struct HashClause {
    std::size_t operator()(const Clause& row) const {
        std::size_t key = 0;
        for (const int literal : row) {
            key = key * 131071 + static_cast<unsigned>(literal);
        }
        return key;
    }
};

Clause clause(int a, int b, int c = 0) {
    Clause row{a, b, c};
    std::ranges::sort(row);
    return row;
}

void verify(const char* cnf_path, const char* proof_path) {
    std::ifstream source(cnf_path, std::ios::binary), proof(proof_path, std::ios::binary);
    if (!source || !proof) {
        throw std::runtime_error("could not open original CNF or sharing certificate");
    }
    const auto bytes = read_dimacs_snapshot(source);
    const auto formula = read_dimacs(bytes);
    std::string header;
    if (!std::getline(proof, header) || header != "hybrid-share 1 " + input_digest(bytes)) {
        throw std::runtime_error("sharing certificate input digest mismatch");
    }
    std::size_t n, first, second;
    std::string sizes;
    std::getline(proof, sizes);
    std::istringstream dimensions(sizes);
    if (!(dimensions >> n >> first >> second) || (dimensions >> std::ws).peek() != EOF ||
        formula.variables > 65'536 || !n || n >= static_cast<std::size_t>(formula.variables) ||
        !first || first >= second) {
        throw std::runtime_error("invalid sharing certificate dimensions");
    }

    std::unordered_set<Clause, HashClause> originals;
    originals.reserve(formula.literals.size() / 4);
    std::array<std::span<const int>, 2> closes;
    std::size_t begin = 0, index = 0;
    for (std::size_t end = 0; end < formula.literals.size(); ++end) {
        if (!formula.literals[end]) {
            std::span<const int> row(formula.literals.data() + begin, end - begin);
            if (row.size() == 2 || row.size() == 3) {
                originals.insert(clause(row[0], row[1], row.size() == 3 ? row[2] : 0));
            }
            ++index;
            if (index == first || index == second) {
                closes[index == second] = row;
            }
            begin = end + 1;
        }
    }

    std::vector<int> aliases(formula.variables + 1);
    std::iota(aliases.begin(), aliases.end(), 0);
    const auto represent = [&](int lit) { return lit > 0 ? aliases[lit] : -aliases[-lit]; };
    const auto complete = [&](int out, int a, int b) {
        return originals.contains(clause(-out, a)) && originals.contains(clause(-out, b)) &&
               originals.contains(clause(out, -a, -b));
    };
    for (std::size_t step = 0; step < n; ++step) {
        std::array<int, 6> arguments;
        for (auto& lit : arguments) {
            if (!(proof >> lit) || !lit || lit < -formula.variables || lit > formula.variables) {
                throw std::runtime_error("invalid sharing certificate literal");
            }
        }
        const auto [out, a, b, other, c, d] = arguments;
        if (std::abs(out) == std::abs(other) || aliases[std::abs(out)] != std::abs(out) ||
            aliases[std::abs(other)] != std::abs(other) || !complete(out, a, b) || !complete(other, c, d) ||
            clause(represent(a), represent(b)) != clause(represent(c), represent(d))) {
            throw std::runtime_error("sharing step does not prove an equivalence");
        }
        aliases[std::abs(out)] = out > 0 ? other : -other;
    }
    if ((proof >> std::ws).peek() != EOF || closes[0].empty() || closes[1].empty()) {
        throw std::runtime_error("invalid terminal gate sharing proof");
    }
    const auto is_unit = [&](std::span<const int> row, int lit) {
        return std::ranges::all_of(row, [&](int pin) { return represent(pin) == lit; });
    };
    const int literal = represent(closes[0].front());
    if (!is_unit(closes[0], literal) || !is_unit(closes[1], -literal)) {
        throw std::runtime_error("closing clauses are not complementary units");
    }
}
}  // namespace

int main(int argc, char** argv) {
    if (argc != 3) {
        std::cerr << "usage: share-proof-check CNF CERTIFICATE\n";
        return 2;
    }
    try {
        verify(argv[1], argv[2]);
        std::cout << "s VERIFIED UNSAT\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "s REJECTED\nc " << error.what() << '\n';
        return 1;
    }
}
