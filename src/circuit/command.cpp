#include "circuit/command.hpp"
#include "circuit/arithmetic.hpp"
#include "input_digest.hpp"

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <sstream>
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

struct ArithmeticSource {
    std::vector<Signal> source_ids;
    std::string bytes;
    Graph graph;

    explicit ArithmeticSource(std::istream& in)
        : bytes(std::istreambuf_iterator<char>(in), {}), graph(parse()) {}

    Signal original(Signal lit) const { return source_ids[lit / 2] ^ (lit & 1); }

private:
    Graph parse() {
        std::istringstream stream(bytes);
        return read_aiger(stream, &source_ids);
    }
};

void write_arithmetic(const ArithmeticProof& proof, const ArithmeticSource& left,
                      const ArithmeticSource& right, std::ostream& out) {
    out << "arithmetic 1 " << (proof.kind == ArithmeticKind::multiply ? "multiply" : "add") << ' '
        << proof.width << ' ' << input_digest(left.bytes) << ' ' << input_digest(right.bytes) << '\n';
    for (std::size_t index = 0; index < proof.steps.size(); ++index) {
        const auto& source = index ? right : left;
        out << proof.steps[index].size() << '\n';
        for (const auto& step : proof.steps[index]) {
            for (const auto lit : step.inputs) {
                out << source.original(lit) << ' ';
            }
            out << source.original(step.sum) << ' ' << source.original(step.carry) << '\n';
        }
    }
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
    } else if (arg == "--arithmetic-proof") {
        arithmetic_proof = value();
    } else if (arg == "--copt=auto") {
        auto_mode = true;
    } else if (arg.starts_with("--copt=")) {
        constexpr std::array modes{"off", "hash", "rewrite", "sweep"};
        const auto match = std::ranges::find(modes, arg.substr(7));
        if (match == modes.end()) {
            throw std::runtime_error("unknown circuit optimization mode");
        }
        auto_mode = false;
        mode = static_cast<Mode>(match - modes.begin());
    } else {
        return false;
    }
    return true;
}

void Command::validate(const char* input, const char* proof) const {
    const bool emits = !view.empty() || !cnf.empty() || !aig.empty() || !anf_trace.empty() || !pb_trace.empty() ||
        !xnf_trace.empty();
    const bool options = compile_only || auto_mode || mode != Mode::off || !miter.empty() || !expected.empty() || emits ||
                         !arithmetic_proof.empty();
    if ((options && !enabled) || (compile_only && (proof || !emits))) {
        throw std::runtime_error("circuit options require --aiger and compile-only requires an emitted artifact");
    }
    if (!enabled) {
        return;
    }
    if (!arithmetic_proof.empty() && (miter.empty() || compile_only || !expected.empty())) {
        throw std::runtime_error("--arithmetic-proof requires an AIGER miter solve");
    }
    std::vector<std::filesystem::path> paths{input};
    if (!miter.empty()) {
        paths.push_back(miter);
    }
    for (const auto& path : {view, cnf, aig, anf_trace, pb_trace, xnf_trace, arithmetic_proof,
                             std::filesystem::path(proof ? proof : "")}) {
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

Graph Command::prepare(std::istream& left, std::span<const int> assumptions, Stats& stats,
                       PreparationStats& preparation) const {
    using Clock = std::chrono::steady_clock;
    const auto started = preparation.timing ? Clock::now() : Clock::time_point{};
    const auto finish = [&](const Graph& first, const Graph* second) {
        const auto read_done = preparation.timing ? Clock::now() : started;
        const auto graph = query(first, second, expected, assumptions);
        const auto query_done = preparation.timing ? Clock::now() : started;
        auto chosen = mode;
        if (auto_mode) {
            chosen = Mode::rewrite;
            preparation.reason = "query_contract";
            const bool emits = !view.empty() || !cnf.empty() || !aig.empty() || !anf_trace.empty();
            if (preparation.packed_solve && !compile_only && !emits && !second && expected.size() == 1) {
                auto support = input_support(graph, &preparation.live_gates);
                for (const auto fixed : assumptions) {
                    support[std::abs(fixed)] = false;
                }
                preparation.free_inputs = std::count(support.begin() + 1, support.end(), true);
                const bool crossover = preparation.early_aig_crossover &&
                    preparation.free_inputs >= 18 && preparation.free_inputs <= 19;
                const bool long_search = preparation.free_inputs >= (crossover ? 18 : 19) &&
                                         preparation.live_gates >= 120'000;
                chosen = long_search ? Mode::rewrite : Mode::off;
                preparation.skip_auto_aig_cuts = crossover;
                preparation.early_aig_codegen = crossover && long_search;
                preparation.reason = crossover ? (long_search ? "early_jit" : "small_cone")
                                               : (long_search ? "large_search" : "short_search");
            }
        }
        preparation.selected = chosen;
        auto optimized = optimize(graph, chosen, stats);
        if (preparation.timing) {
            preparation.measured = true;
            preparation.read_seconds = std::chrono::duration<double>(read_done - started).count();
            preparation.query_seconds = std::chrono::duration<double>(query_done - read_done).count();
            preparation.optimize_seconds = std::chrono::duration<double>(Clock::now() - query_done).count();
        }
        return optimized;
    };
    if (!arithmetic_proof.empty()) {
        std::ifstream input(miter, std::ios::binary);
        if (!input) {
            throw std::runtime_error("could not open the second circuit");
        }
        const ArithmeticSource first(left), second(input);
        const auto proof = arithmetic_miter(first.graph, second.graph);
        if (proof && std::ranges::all_of(assumptions, [&](int lit) {
                return lit && std::abs(std::int64_t(lit)) <= static_cast<std::int64_t>(first.graph.inputs);
            })) {
            output(arithmetic_proof, [&](auto& out) { write_arithmetic(*proof, first, second, out); });
            stats.source_nodes = first.graph.nodes.size() + second.graph.nodes.size() - 2 * (first.graph.inputs + 1);
            Graph result(first.graph.inputs);
            result.outputs = {0};
            return result;
        }
        output(arithmetic_proof, [](auto&) {});
        return finish(first.graph, &second.graph);
    }
    const auto first = read_aiger(left);
    if (!miter.empty()) {
        std::ifstream input(miter, std::ios::binary);
        if (!input) {
            throw std::runtime_error("could not open the second circuit");
        }
        const auto second = read_aiger(input);
        return finish(first, &second);
    }
    return finish(first, nullptr);
}

void Command::emit(const Graph& graph, const Cnf& formula) const {
    output(view, [&](auto& out) { write_view(graph, out); });
    output(cnf, [&](auto& out) { write_cnf(formula, out); });
    output(aig, [&](auto& out) { write_aig(graph, out); });
}

void log_stats(std::ostream& out, const Stats& s, CnfDimensions dimensions) {
    out << "c circuit_stats source_nodes=" << s.source_nodes << " live_nodes=" << s.live_nodes
        << " xor_nodes=" << s.xor_nodes << " ite_nodes=" << s.ite_nodes << " small_cuts=" << s.small_cuts
        << " equivalences=" << s.equivalences << " sweep_candidates=" << s.sweep_candidates
        << " sweep_merges=" << s.sweep_merges << " sweep_counterexamples=" << s.sweep_counterexamples
        << " sweep_unknown=" << s.sweep_unknown << " cnf_variables=" << dimensions.variables
        << " cnf_clauses=" << dimensions.clauses << '\n';
}
}  // namespace circuit
