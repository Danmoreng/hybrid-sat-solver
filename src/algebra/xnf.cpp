#include "algebra/xnf.hpp"

#include <algorithm>
#include <charconv>
#include <cstdlib>
#include <deque>
#include <limits>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>

namespace xnf {
namespace {
std::size_t number(std::string_view token) {
    std::size_t value;
    const auto [end, error] = std::from_chars(token.data(), token.data() + token.size(), value);
    if (error != std::errc{} || end != token.data() + token.size()) {
        throw std::runtime_error("invalid XNF integer");
    }
    return value;
}

Atom read_atom(std::string_view token, int maximum) {
    const bool rhs = !token.starts_with('-');
    if (!rhs) {
        token.remove_prefix(1);
    }
    std::vector<int> written;
    while (true) {
        const auto end = token.find('+');
        const auto variable = number(token.substr(0, end));
        if (!variable || variable > static_cast<std::size_t>(maximum)) {
            throw std::runtime_error("XNF variable outside the source range");
        }
        written.push_back(static_cast<int>(variable));
        if (end == std::string_view::npos) {
            break;
        }
        token.remove_prefix(end + 1);
    }
    std::ranges::sort(written);
    Atom result{{}, rhs};
    for (const int var : written) {
        if (!result.variables.empty() && result.variables.back() == var) {
            result.variables.pop_back();
        } else {
            result.variables.push_back(var);
        }
    }
    return result;
}

bool tautology(const Clause& row) {
    return !row.empty() && row.front().variables.empty() && !row.front().rhs;
}

Clause canonical(Clause clause) {
    std::ranges::sort(clause);
    const auto duplicates = std::ranges::unique(clause);
    clause.erase(duplicates.begin(), duplicates.end());
    if (tautology(clause) || std::ranges::adjacent_find(clause, {}, &Atom::variables) != clause.end()) {
        return {Atom{{}, false}};
    }
    if (!clause.empty() && clause.front().variables.empty()) {
        clause.erase(clause.begin());
    }
    return clause;
}
}  // namespace

System read(std::istream& in) {
    System result;
    std::size_t expected = 0;
    bool header = false;
    std::string line;
    while (std::getline(in, line)) {
        std::istringstream fields(line);
        std::string token;
        if (!(fields >> token) || token.starts_with('c')) {
            continue;
        }
        if (!header) {
            std::string format, variables, clauses, extra;
            if (token != "p" || !(fields >> format >> variables >> clauses) ||
                (format != "xnf" && format != "cnf") || fields >> extra) {
                throw std::runtime_error("expected XNF header");
            }
            const auto count = number(variables);
            expected = number(clauses);
            if (count >= std::numeric_limits<int>::max() - 1 || expected >= std::numeric_limits<int>::max()) {
                throw std::runtime_error("XNF dimensions out of range");
            }
            result.variables = static_cast<int>(count);
            header = true;
            continue;
        }
        Clause clause;
        while (token != "0") {
            clause.push_back(read_atom(token, result.variables));
            if (!(fields >> token)) {
                throw std::runtime_error("unterminated XNF clause");
            }
        }
        if (fields >> token || result.clauses.size() >= expected) {
            throw std::runtime_error("unexpected XNF clause or trailing token");
        }
        result.clauses.push_back(canonical(std::move(clause)));
    }
    if (!header || result.clauses.size() != expected) {
        throw std::runtime_error("XNF clause count mismatch");
    }
    return result;
}

void require_assumptions(System& formula, std::span<const int> assumptions) {
    for (const auto lit : assumptions) {
        if (!lit || lit < -formula.variables || lit > formula.variables) {
            throw std::runtime_error("XNF assumption outside the source range");
        }
        formula.clauses.push_back({Atom{{std::abs(lit)}, lit > 0}});
    }
}

std::vector<Step> resolve(const System& formula) {
    if (formula.clauses.size() > 256 || formula.variables > 4096) {
        return {};
    }
    std::size_t source_cells = 0;
    for (const auto& clause : formula.clauses) {
        for (const auto& atom : clause) {
            source_cells += atom.variables.size() + 1;
            if (source_cells > 65'536) {
                return {};
            }
        }
    }
    std::deque<Clause> clauses(formula.clauses.begin(), formula.clauses.end());
    std::set<Clause> known(clauses.begin(), clauses.end());
    std::map<Atom, std::vector<std::pair<std::size_t, std::size_t>>> seen;
    std::vector<Step> trace;
    std::size_t work = 20'000;
    for (std::size_t right = 0; right < clauses.size(); ++right) {
        const auto& row = clauses[right];
        if (row.size() > 4 || tautology(row) || std::ranges::any_of(row, [](const auto& atom) {
                return atom.variables.size() > 32;
            })) {
            continue;
        }
        for (std::size_t j = 0; j < row.size(); ++j) {
            auto opposite = row[j];
            opposite.rhs = !opposite.rhs;
            const auto prior = seen.find(opposite);
            if (prior == seen.end()) {
                continue;
            }
            for (const auto [left, i] : prior->second) {
                if (!work || trace.size() == 128) {
                    return trace;
                }
                --work;
                Clause merged;
                for (std::size_t k = 0; k < clauses[left].size(); ++k) {
                    if (k != i) {
                        merged.push_back(clauses[left][k]);
                    }
                }
                for (std::size_t k = 0; k < row.size(); ++k) {
                    if (k != j) {
                        merged.push_back(row[k]);
                    }
                }
                auto derived = canonical(std::move(merged));
                if (derived.size() > 3 || tautology(derived) || !known.insert(derived).second) {
                    continue;
                }
                clauses.push_back(derived);
                trace.push_back({left, right, i, j, std::move(derived)});
                if (trace.back().resolvent.empty()) {
                    return trace;
                }
            }
        }
        for (std::size_t j = 0; j < row.size(); ++j) {
            seen[row[j]].emplace_back(right, j);
        }
    }
    return trace;
}

void write_trace(std::span<const Step> trace, std::ostream& out) {
    out << "p xnf-resolution 1 " << trace.size() << '\n';
    for (const auto& step : trace) {
        out << step.left << ' ' << step.right << ' ' << step.left_atom << ' ' << step.right_atom << '\n';
    }
}

circuit::Graph encode(const System& formula, Mode mode, std::span<const Step> trace) {
    circuit::Graph result(formula.variables);
    result.outputs.push_back(1);
    std::map<std::vector<int>, circuit::Signal> definitions;
    const auto parity_signal = [&](const std::vector<int>& vars) {
        if (vars.empty()) {
            return circuit::Signal{0};
        }
        if (mode != Mode::separate) {
            if (const auto found = definitions.find(vars); found != definitions.end()) {
                return found->second;
            }
        }
        circuit::Signal value = 2 * static_cast<circuit::Signal>(vars.front());
        for (std::size_t i = 1; i < vars.size(); ++i) {
            value = result.add(circuit::Op::parity, value, 2 * static_cast<circuit::Signal>(vars[i]));
        }
        if (mode != Mode::separate) {
            definitions.emplace(vars, value);
        }
        return value;
    };
    const auto require = [&](const Clause& clause) {
        circuit::Signal signal = 0;
        for (const auto& atom : clause) {
            const auto next = parity_signal(atom.variables) ^ !atom.rhs;
            signal = signal == 0 ? next : result.add(circuit::Op::conjunction, signal ^ 1, next ^ 1) ^ 1;
        }
        auto& query = result.outputs.front();
        if (query && signal != 1) {
            query = query == 1 || !signal ? signal : result.add(circuit::Op::conjunction, query, signal);
        }
    };
    for (const auto& row : formula.clauses) {
        require(row);
    }
    for (const auto& step : trace) {
        require(step.resolvent);
    }
    return result;
}

}  // namespace xnf
