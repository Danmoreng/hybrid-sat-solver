#include "circuit/circuit.hpp"

#include <algorithm>
#include <charconv>
#include <limits>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>

namespace circuit {

Graph::Graph(std::size_t input_count) : inputs(input_count) {
    if (inputs > std::numeric_limits<int>::max() - 1) {
        throw std::runtime_error("too many circuit inputs");
    }
    nodes.resize(inputs + 1, Gate{Op::input});
}

Signal Graph::add(Op op, Signal a, Signal b, Signal c) {
    if (nodes.size() >= std::numeric_limits<int>::max()) {
        throw std::runtime_error("too many circuit gates");
    }
    const auto id = static_cast<Signal>(nodes.size());
    nodes.push_back({op, {a, b, c}});
    return 2 * id;
}

namespace {
Signal number(std::string_view token) {
    Signal value;
    const auto [end, error] = std::from_chars(token.data(), token.data() + token.size(), value);
    if (error != std::errc{} || end != token.data() + token.size()) {
        throw std::runtime_error("invalid AIGER integer");
    }
    return value;
}

std::string require_line(std::istream& in) {
    std::string line;
    if (!std::getline(in, line)) {
        throw std::runtime_error("truncated AIGER stream");
    }
    return line;
}

std::vector<Signal> numbers(const std::string& line) {
    std::vector<Signal> values;
    std::istringstream tokens(line);
    std::string token;
    while (tokens >> token) {
        values.push_back(number(token));
    }
    return values;
}

Signal scalar(std::istream& in) {
    const auto row = numbers(require_line(in));
    if (row.size() != 1) {
        throw std::runtime_error("expected one AIGER literal");
    }
    return row[0];
}

Signal delta(std::istream& in) {
    std::uint64_t result = 0;
    for (unsigned shift = 0; shift <= 28; shift += 7) {
        const int byte = in.get();
        if (byte == std::char_traits<char>::eof()) {
            break;
        }
        result |= std::uint64_t(byte & 127) << shift;
        if (!(byte & 128) && result <= std::numeric_limits<Signal>::max()) {
            return static_cast<Signal>(result);
        }
    }
    throw std::runtime_error("invalid AIGER binary delta");
}

void append_delta(std::ostream& out, Signal value) {
    while (value >= 128) {
        out.put(static_cast<char>((value & 127) | 128));
        value >>= 7;
    }
    out.put(static_cast<char>(value));
}

void read_symbols(std::istream& in, Signal inputs, Signal outputs) {
    std::string row;
    while (std::getline(in, row)) {
        if (row.empty() || row == "\r") {
            continue;
        }
        if (row == "c" || row == "c\r") {
            return;
        }
        const auto space = row.find(' ');
        if (space == std::string::npos || space < 2 || (row[0] != 'i' && row[0] != 'o') ||
            number(std::string_view(row).substr(1, space - 1)) >= (row[0] == 'i' ? inputs : outputs)) {
            throw std::runtime_error("unsupported AIGER extension or malformed symbol");
        }
    }
}
}  // namespace

Graph read_aiger(std::istream& in, std::vector<Signal>* source_ids) {
    std::istringstream header(require_line(in));
    std::string type;
    header >> type;
    std::string remainder;
    std::getline(header, remainder);
    const auto fields = numbers(remainder);
    const bool binary = type == "aig";
    if ((type != "aag" && !binary) || fields.size() < 5 || fields.size() > 9) {
        throw std::runtime_error("expected an AIGER aag or aig header");
    }
    const auto max = fields[0], inputs = fields[1], outputs = fields[3], gates = fields[4];
    if (fields[2] || std::any_of(fields.begin() + 5, fields.end(), [](auto x) { return x != 0; })) {
        throw std::runtime_error("AIGER latches and property sections are outside the combinational subset");
    }
    if (max >= std::numeric_limits<int>::max() || std::uint64_t(inputs) + gates > max ||
        (binary && std::uint64_t(inputs) + gates != max)) {
        throw std::runtime_error("invalid AIGER dimensions");
    }
    const auto check = [&](Signal lit) {
        if (lit / 2 > max) {
            throw std::runtime_error("AIGER literal exceeds header");
        }
    };
    // Grow while parsing. An untrusted header alone must not allocate the declared graph.
    Graph graph;
    graph.inputs = inputs;
    if (source_ids) {
        source_ids->assign(1, 0);
    }
    std::unordered_map<Signal, Signal> mapped;
    if (!binary) {
        mapped.emplace(0, 0);
    }
    for (Signal index = 1; index <= inputs; ++index) {
        const auto lit = binary ? 2 * index : scalar(in);
        if (!binary) {
            check(lit);
            if (!lit || (lit & 1) || !mapped.emplace(lit / 2, 2 * index).second) {
                throw std::runtime_error("invalid or repeated AIGER input");
            }
        }
        graph.nodes.push_back({Op::input});
        if (source_ids) {
            source_ids->push_back(lit);
        }
    }
    std::vector<Signal> output_lits;
    for (Signal index = 0; index < outputs; ++index) {
        const auto lit = scalar(in);
        check(lit);
        output_lits.push_back(lit);
    }

    if (binary) {
        // Binary AIGER uses consecutive IDs and references only earlier nodes.
        for (Signal index = 0; index < gates; ++index) {
            const auto lhs = 2 * (inputs + index + 1);
            const auto earlier = delta(in);
            if (!earlier || earlier > lhs) {
                throw std::runtime_error("invalid first AIGER delta");
            }
            const auto a = lhs - earlier;
            const auto next = delta(in);
            if (next > a) {
                throw std::runtime_error("invalid second AIGER delta");
            }
            graph.add(Op::conjunction, a, a - next);
            if (source_ids) {
                source_ids->push_back(lhs);
            }
        }
        read_symbols(in, inputs, outputs);
        graph.outputs = std::move(output_lits);
        return graph;
    }

    std::map<Signal, std::array<Signal, 2>> pending;
    for (Signal index = 0; index < gates; ++index) {
        const auto row = numbers(require_line(in));
        if (row.size() != 3) {
            throw std::runtime_error("expected an AIGER AND definition");
        }
        const auto lhs = row[0], a = row[1], b = row[2];
        check(lhs);
        check(a);
        check(b);
        if (!lhs || (lhs & 1) || mapped.contains(lhs / 2) ||
            !pending.emplace(lhs / 2, std::array{a, b}).second) {
            throw std::runtime_error("invalid or repeated AIGER gate");
        }
    }
    read_symbols(in, inputs, outputs);

    std::map<Signal, unsigned> unresolved;
    std::unordered_map<Signal, std::vector<Signal>> users;
    std::vector<Signal> ready;
    for (const auto& [id, args] : pending) {
        auto& count = unresolved[id];
        for (auto input : args) {
            const auto dependency = input / 2;
            if (!mapped.contains(dependency)) {
                if (!pending.contains(dependency)) {
                    throw std::runtime_error("undefined AIGER gate input");
                }
                users[dependency].push_back(id);
                ++count;
            }
        }
        if (!count) {
            ready.push_back(id);
        }
    }
    const auto translate = [&](Signal lit) {
        const auto found = mapped.find(lit / 2);
        if (found == mapped.end()) {
            throw std::runtime_error("undefined AIGER signal");
        }
        return found->second ^ (lit & 1);
    };
    for (std::size_t next = 0; next < ready.size(); ++next) {
        const auto id = ready[next];
        const auto& args = pending.at(id);
        mapped.emplace(id, graph.add(Op::conjunction, translate(args[0]), translate(args[1])));
        if (source_ids) {
            source_ids->push_back(2 * id);
        }
        if (const auto found = users.find(id); found != users.end()) {
            for (const auto user : found->second) {
                if (!--unresolved.at(user)) {
                    ready.push_back(user);
                }
            }
        }
    }
    if (ready.size() != pending.size()) {
        throw std::runtime_error("cyclic AIGER definitions");
    }
    for (const auto lit : output_lits) {
        graph.outputs.push_back(translate(lit));
    }
    return graph;
}

void write_aig(const Graph& graph, std::ostream& out) {
    Graph lowered(graph.inputs);
    std::vector<Signal> mapped(graph.nodes.size());
    for (std::size_t index = 1; index <= graph.inputs; ++index) {
        mapped[index] = 2 * index;
    }
    const auto map = [&](Signal lit) { return mapped[lit / 2] ^ (lit & 1); };
    const auto conjunction = [&](Signal a, Signal b) { return lowered.add(Op::conjunction, a, b); };
    for (std::size_t index = graph.inputs + 1; index < graph.nodes.size(); ++index) {
        const auto& [op, args] = graph.nodes[index];
        const auto a = map(args[0]), b = map(args[1]);
        switch (op) {
        case Op::conjunction:
            mapped[index] = conjunction(a, b);
            break;
        case Op::parity: {
            const auto left = conjunction(a, b ^ 1);
            const auto right = conjunction(a ^ 1, b);
            mapped[index] = conjunction(left ^ 1, right ^ 1) ^ 1;
            break;
        }
        case Op::select: {
            const auto left = conjunction(a, b);
            const auto right = conjunction(a ^ 1, map(args[2]));
            mapped[index] = conjunction(left ^ 1, right ^ 1) ^ 1;
            break;
        }
        case Op::input:
            throw std::logic_error("unexpected AIG input during lowering");
        }
    }
    out << "aig " << lowered.nodes.size() - 1 << ' ' << graph.inputs << " 0 " << graph.outputs.size()
        << ' ' << lowered.nodes.size() - 1 - graph.inputs << '\n';
    for (const auto lit : graph.outputs) {
        out << map(lit) << '\n';
    }
    for (std::size_t index = graph.inputs + 1; index < lowered.nodes.size(); ++index) {
        const auto lhs = static_cast<Signal>(2 * index);
        const auto& args = lowered.nodes[index].args;
        const auto [b, a] = std::minmax(args[0], args[1]);
        append_delta(out, lhs - a);
        append_delta(out, a - b);
    }
}

void write_view(const Graph& graph, std::ostream& out) {
    out << "p hc " << graph.inputs << ' ' << graph.outputs.size() << ' '
        << graph.nodes.size() - graph.inputs - 1 << '\n';
    for (const auto lit : graph.outputs) {
        out << lit << '\n';
    }
    for (std::size_t index = graph.inputs + 1; index < graph.nodes.size(); ++index) {
        const auto& [op, args] = graph.nodes[index];
        out << (op == Op::conjunction ? "and" : op == Op::parity ? "xor" : "ite");
        for (std::size_t position = 0; position < num_args(op); ++position) {
            out << ' ' << args[position];
        }
        out << '\n';
    }
}

}  // namespace circuit
