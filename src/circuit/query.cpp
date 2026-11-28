#include "circuit/circuit.hpp"

#include <algorithm>
#include <cstdlib>
#include <initializer_list>
#include <stdexcept>

namespace circuit {
namespace {
std::vector<Signal> append(Graph& target, const Graph& source) {
    std::vector<Signal> aliases(source.nodes.size());
    for (std::size_t i = 1; i <= source.inputs; ++i) {
        aliases[i] = 2 * i;
    }
    const auto translate = [&](Signal lit) { return aliases[lit / 2] ^ (lit & 1); };
    for (std::size_t i = source.inputs + 1; i < source.nodes.size(); ++i) {
        const auto& [op, args] = source.nodes[i];
        aliases[i] = target.add(op, translate(args[0]), translate(args[1]), translate(args[2]));
    }
    std::vector<Signal> outputs;
    for (const auto lit : source.outputs) {
        outputs.push_back(translate(lit));
    }
    return outputs;
}

struct Encoder {
    Cnf cnf;
    void clause(std::initializer_list<Signal> literals) {
        for (const auto lit : literals) {
            if (lit == 1) {
                return;
            }
        }
        for (const auto lit : literals) {
            if (lit > 1) {
                const int var = lit / 2;
                cnf.literals.push_back(lit & 1 ? -var : var);
            }
        }
        cnf.literals.push_back(0);
    }
};
struct ClauseCounter {
    std::size_t clauses = 0;
    void clause(std::initializer_list<Signal> literals) {
        clauses += std::ranges::find(literals, Signal{1}) == literals.end();
    }
};

bool constant_query(const Graph& graph, bool assert_output) {
    return assert_output && graph.outputs.size() == 1 && graph.outputs.front() < 2;
}

int encoded_variables(const Graph& graph, bool assert_output) {
    return static_cast<int>(constant_query(graph, assert_output) ? graph.inputs : graph.nodes.size() - 1);
}

}  // namespace

Graph query(const Graph& left, const Graph* right,
            std::span<const std::pair<std::size_t, bool>> expected, std::span<const int> assumptions) {
    if (right && (left.inputs != right->inputs || left.outputs.size() != right->outputs.size() ||
                  !expected.empty())) {
        throw std::runtime_error("miter requires identical interface sizes and no output assertions");
    }
    if (!right && expected.empty()) {
        throw std::runtime_error("a circuit query requires at least one output assertion or a miter");
    }
    Graph result(left.inputs);
    const auto outputs = append(result, left);
    Signal root = 1;
    const auto require = [&](Signal lit) {
        root = root == 1 ? lit : result.add(Op::conjunction, root, lit);
    };
    if (right) {
        const auto other = append(result, *right);
        Signal equal = 1;
        for (std::size_t index = 0; index < outputs.size(); ++index) {
            const auto difference = result.add(Op::parity, outputs[index], other[index]);
            equal = equal == 1 ? difference ^ 1 : result.add(Op::conjunction, equal, difference ^ 1);
        }
        require(equal ^ 1);
    } else {
        for (const auto [index, value] : expected) {
            if (index >= outputs.size()) {
                throw std::runtime_error("asserted output index outside circuit");
            }
            require(outputs[index] ^ !value);
        }
    }
    for (const auto lit : assumptions) {
        if (!lit || static_cast<std::size_t>(std::abs(std::int64_t(lit))) > left.inputs) {
            throw std::runtime_error("assumption outside circuit primary inputs");
        }
        require(2 * static_cast<Signal>(std::abs(lit)) + (lit < 0));
    }
    result.outputs.push_back(root);
    return result;
}

std::vector<bool> input_support(const Graph& graph, std::size_t* live_gates) {
    std::vector<bool> live(graph.nodes.size());
    live[graph.outputs.front() / 2] = true;
    for (std::size_t i = graph.nodes.size(); i-- > graph.inputs + 1;) {
        if (live[i]) {
            const auto& [op, args] = graph.nodes[i];
            for (std::size_t j = 0; j < num_args(op); ++j) live[args[j] / 2] = true;
        }
    }
    if (live_gates) {
        *live_gates = std::count(live.begin() + graph.inputs + 1, live.end(), true);
    }
    live.resize(graph.inputs + 1);
    return live;
}

namespace {
template<typename Output>
void encode_clauses(const Graph& graph, bool assert_output, Output& encoder) {
    if (constant_query(graph, assert_output)) {
        encoder.clause({graph.outputs.front()});
        return;
    }
    for (std::size_t index = graph.inputs + 1; index < graph.nodes.size(); ++index) {
        const auto output = static_cast<Signal>(2 * index);
        const auto& [op, inputs] = graph.nodes[index];
        const auto [a, b, c] = inputs;
        switch (op) {
        case Op::conjunction:
            encoder.clause({output ^ 1, a});
            encoder.clause({output ^ 1, b});
            encoder.clause({output, a ^ 1, b ^ 1});
            break;
        case Op::parity:
            encoder.clause({a ^ 1, b ^ 1, output ^ 1});
            encoder.clause({a, b, output ^ 1});
            encoder.clause({a, b ^ 1, output});
            encoder.clause({a ^ 1, b, output});
            break;
        case Op::select:
            encoder.clause({a ^ 1, b ^ 1, output});
            encoder.clause({a ^ 1, b, output ^ 1});
            encoder.clause({a, c ^ 1, output});
            encoder.clause({a, c, output ^ 1});
            break;
        case Op::input:
            throw std::logic_error("input after gates in circuit encoder");
        }
    }
    if (assert_output) {
        if (graph.outputs.size() != 1) {
            throw std::logic_error("expected a single query output");
        }
        encoder.clause({graph.outputs.front()});
    }
}
}  // namespace

Cnf encode(const Graph& graph, bool assert_output) {
    Encoder encoder{{encoded_variables(graph, assert_output), {}, {}}};
    encode_clauses(graph, assert_output, encoder);
    return std::move(encoder.cnf);
}

CnfDimensions encoded_dimensions(const Graph& graph, bool assert_output) {
    ClauseCounter counter;
    encode_clauses(graph, assert_output, counter);
    return {encoded_variables(graph, assert_output), counter.clauses};
}

void write_cnf(const Cnf& cnf, std::ostream& out) {
    std::size_t count = 0;
    for (const auto lit : cnf.literals) {
        count += lit == 0;
    }
    out << "p cnf " << cnf.variables << ' ' << count << '\n';
    for (const auto lit : cnf.literals) {
        if (lit) {
            out << lit << ' ';
        } else {
            out << "0\n";
        }
    }
}

}  // namespace circuit
