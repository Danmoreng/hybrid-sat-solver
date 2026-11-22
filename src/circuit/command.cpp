#include "circuit/command.hpp"

#include <algorithm>
#include <charconv>
#include <fstream>
#include <set>
#include <stdexcept>
#include <string_view>

namespace circuit {
namespace {
std::pair<std::size_t, bool> output_assertion(std::string_view text) {
    const auto equal = text.find('=');
    if (equal == std::string_view::npos || (text.substr(equal + 1) != "0" && text.substr(equal + 1) != "1")) {
        throw std::runtime_error("expected an output assertion of the form INDEX=BIT");
    }
    std::size_t index;
    const auto [ptr, ec] = std::from_chars(text.data(), text.data() + equal, index);
    if (ec != std::errc{} || ptr != text.data() + equal) {
        throw std::runtime_error("invalid zero-based output index");
    }
    return {index, text.back() == '1'};
}

void output(const std::filesystem::path& path, const auto& write) {
    if (path.empty()) {
        return;
    }
    std::ofstream out(path, std::ios::binary);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    write(out);
    out.close();
}
}  // namespace

bool Command::parse(std::string_view arg, int& index, int argc, char** argv) {
    const auto value = [&]() -> const char* {
        if (index + 2 >= argc) {
            throw std::runtime_error("circuit option requires a value before the input path");
        }
        return argv[++index];
    };
    if (arg == "--aiger") {
        enabled = true;
    } else if (arg == "--compile-only") {
        compile_only = true;
    } else if (arg == "--expect") {
        expected.push_back(output_assertion(value()));
    } else if (arg == "--miter") {
        miter = value();
    } else if (arg == "--emit-view") {
        view = value();
    } else if (arg == "--emit-cnf") {
        cnf = value();
    } else if (arg == "--emit-aig") {
        aig = value();
    } else if (arg == "--emit-anf-trace") {
        anf_trace = value();
    } else if (arg == "--emit-pb-trace") {
        pb_trace = value();
    } else if (arg == "--emit-xnf-trace") {
        xnf_trace = value();
    } else if (arg.starts_with("--copt=")) {
        constexpr std::array modes{"off", "hash", "rewrite", "sweep"};
        const auto match = std::ranges::find(modes, arg.substr(7));
        if (match == modes.end()) {
            throw std::runtime_error("unknown circuit optimization mode");
        }
        mode = static_cast<Mode>(match - modes.begin());
    } else {
        return false;
    }
    return true;
}

void Command::validate(const char* input, const char* proof) const {
    const bool emits = !view.empty() || !cnf.empty() || !aig.empty() || !anf_trace.empty() || !pb_trace.empty() ||
        !xnf_trace.empty();
    const bool options = compile_only || mode != Mode::off || !miter.empty() || !expected.empty() || emits;
    if ((options && !enabled) || (compile_only && (proof || !emits))) {
        throw std::runtime_error("circuit options require --aiger and compile-only requires an emitted artifact");
    }
    if (!enabled) {
        return;
    }
    std::vector<std::filesystem::path> paths{input};
    if (!miter.empty()) {
        paths.push_back(miter);
    }
    for (const auto& path : {view, cnf, aig, anf_trace, pb_trace, xnf_trace, std::filesystem::path(proof ? proof : "")}) {
        if (path.empty()) {
            continue;
        }
        for (const auto& existing : paths) {
            if (std::filesystem::weakly_canonical(path) == std::filesystem::weakly_canonical(existing) ||
                (std::filesystem::exists(path) && std::filesystem::exists(existing) &&
                 std::filesystem::equivalent(path, existing))) {
                throw std::runtime_error("circuit outputs must use distinct files");
            }
        }
        paths.push_back(path);
    }
}

Graph Command::prepare(std::istream& left, std::span<const int> assumptions, Stats& stats) const {
    const auto first = read_aiger(left);
    if (!miter.empty()) {
        std::ifstream input(miter, std::ios::binary);
        if (!input) {
            throw std::runtime_error("could not open the second circuit");
        }
        const auto second = read_aiger(input);
        return optimize(query(first, &second, expected, assumptions), mode, stats);
    }
    return optimize(query(first, nullptr, expected, assumptions), mode, stats);
}

void Command::emit(const Graph& graph, const Cnf& formula) const {
    output(view, [&](auto& out) { write_view(graph, out); });
    output(cnf, [&](auto& out) { write_cnf(formula, out); });
    output(aig, [&](auto& out) { write_aig(graph, out); });
}

void log_stats(std::ostream& out, const Stats& s, const Cnf& cnf) {
    out << "c circuit_stats source_nodes=" << s.source_nodes << " live_nodes=" << s.live_nodes
        << " xor_nodes=" << s.xor_nodes << " ite_nodes=" << s.ite_nodes << " small_cuts=" << s.small_cuts
        << " equivalences=" << s.equivalences << " sweep_candidates=" << s.sweep_candidates
        << " sweep_merges=" << s.sweep_merges << " sweep_counterexamples=" << s.sweep_counterexamples
        << " sweep_unknown=" << s.sweep_unknown << " cnf_variables=" << cnf.variables
        << " cnf_clauses=" << std::ranges::count(cnf.literals, 0) << '\n';
}
}  // namespace circuit
