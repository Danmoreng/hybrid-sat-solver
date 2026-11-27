#include "circuit/circuit.hpp"

#include <algorithm>
#include <bit>
#include <chrono>
#include <cstdlib>
#include <numeric>
#include <tuple>

#if (defined(__x86_64__) || defined(__i386__)) && (defined(__GNUC__) || defined(__clang__))
#include <immintrin.h>
#define CIRCUIT_PACKED_AVX2 1
#endif

namespace circuit {
namespace {
using Clock = std::chrono::steady_clock;

struct Instruction {
    Op op;
    Signal output;
    std::array<Signal, 3> args;
};

struct EvaluationPlan {
    std::vector<Instruction> instructions;
    Signal root = 0;
    std::size_t slots = 0;
};

EvaluationPlan make_plan(const Graph& graph, bool grouped) {
    const auto first_gate = graph.inputs + 1;
    std::vector<Signal> order(graph.nodes.size() - first_gate);
    std::iota(order.begin(), order.end(), static_cast<Signal>(first_gate));
    if (grouped) {
        std::vector<unsigned> depth(graph.nodes.size());
        for (const Signal node : order) {
            const auto [a, b, c] = graph.nodes[node].args;
            depth[node] = 1 + std::max({depth[a / 2], depth[b / 2], depth[c / 2]});
        }
        std::ranges::sort(order, {}, [&](Signal node) {
            return std::tuple{depth[node], graph.nodes[node].op, node};
        });
    }
    std::vector<std::size_t> last(graph.nodes.size());
    for (std::size_t i = 0; i < order.size(); ++i) {
        for (const Signal pin : graph.nodes[order[i]].args) last[pin / 2] = i + 1;
    }
    last[graph.outputs.front() / 2] = order.size() + 1;
    std::vector<Signal> aliases(graph.nodes.size()), available;
    std::iota(aliases.begin(), aliases.begin() + first_gate, Signal{0});
    EvaluationPlan plan;
    plan.slots = first_gate;
    plan.instructions.reserve(order.size());
    const auto translate = [&](Signal signal) { return 2 * aliases[signal / 2] + (signal & 1); };
    for (std::size_t i = 0; i < order.size(); ++i) {
        const auto node = order[i];
        const auto& [op, args] = graph.nodes[node];
        const std::array pins{translate(args[0]), translate(args[1]), translate(args[2])};
        for (const Signal pin : args) {
            const auto source = pin / 2;
            if (source >= first_gate && last[source] == i + 1) {
                available.push_back(aliases[source]);
                last[source] = 0;
            }
        }
        const auto slot = available.empty() ? static_cast<Signal>(plan.slots++) : available.back();
        if (!available.empty()) available.pop_back();
        aliases[node] = slot;
        plan.instructions.push_back({op, slot, pins});
        if (!last[node]) available.push_back(slot);
    }
    plan.root = translate(graph.outputs.front());
    return plan;
}

constexpr std::uint64_t inverted(Signal pin) { return -std::uint64_t(pin & 1); }

template<std::size_t words>
using Block = std::array<std::uint64_t, words>;

template<std::size_t words>
void execute_gate(std::vector<Block<words>>& values, std::size_t out, std::array<Signal, 3> pins, Op op) {
    const auto [a, b, c] = pins;
    const auto& left = values[a / 2];
    const auto& right = values[b / 2];
    const auto& third = values[c / 2];
    for (std::size_t w = 0; w < words; ++w) {
        values[out][w] = evaluate_gate(op, left[w] ^ inverted(a), right[w] ^ inverted(b), third[w] ^ inverted(c));
    }
}

#ifdef CIRCUIT_PACKED_AVX2
using WideValues = std::vector<Block<8>>;

[[gnu::target("avx2")]]
__m256i load_pin(const WideValues& values, Signal pin, std::size_t offset) {
    const auto* ptr = values[pin / 2].data() + offset;
    return _mm256_xor_si256(_mm256_loadu_si256(reinterpret_cast<const __m256i*>(ptr)),
                            _mm256_set1_epi64x(-std::int64_t(pin & 1)));
}

[[gnu::target("avx2")]]
void avx_gate(WideValues& values, std::size_t output, std::array<Signal, 3> pins, Op op) {
    for (std::size_t offset = 0; offset < 8; offset += 4) {
        const auto left = load_pin(values, pins[0], offset);
        const auto right = load_pin(values, pins[1], offset);
        const auto result = op == Op::conjunction ? _mm256_and_si256(left, right)
            : op == Op::parity ? _mm256_xor_si256(left, right)
            : _mm256_or_si256(_mm256_and_si256(left, right),
                              _mm256_andnot_si256(left, load_pin(values, pins[2], offset)));
        _mm256_storeu_si256(reinterpret_cast<__m256i*>(values[output].data() + offset), result);
    }
}

[[gnu::target("avx2")]]
void avx_range(WideValues& values, const Graph& graph, std::size_t begin, std::size_t end) {
    for (auto i = begin; i < end; ++i) {
        const auto& [op, args] = graph.nodes[i];
        avx_gate(values, i, args, op);
    }
}

[[gnu::target("avx2")]]
void avx_batch(WideValues& values, const Graph& graph, const EvaluationPlan& plan, bool materialize) {
    if (materialize) {
        for (const auto& instruction : plan.instructions) {
            avx_gate(values, instruction.output, instruction.args, instruction.op);
        }
    } else {
        avx_range(values, graph, graph.inputs + 1, graph.nodes.size());
    }
}
#endif

std::vector<bool> input_support(const Graph& graph) {
    std::vector<bool> live(graph.nodes.size());
    live[graph.outputs.front() / 2] = true;
    for (std::size_t i = graph.nodes.size(); i-- > graph.inputs + 1;) {
        if (live[i]) {
            const auto& [op, args] = graph.nodes[i];
            for (std::size_t j = 0; j < num_args(op); ++j) live[args[j] / 2] = true;
        }
    }
    live.resize(graph.inputs + 1);
    return live;
}

bool propagate_output(const Graph& graph, std::vector<int>& model, PackedStats& stats) {
    constexpr signed char unknown = -1;
    std::vector<signed char> fixed(graph.nodes.size(), unknown);
    fixed[0] = 0;
    for (std::size_t i = 0; i < model.size(); ++i) {
        if (model[i]) fixed[i + 1] = model[i] > 0;
    }
    bool changed = false;
    const auto force = [&](Signal pin, bool value) {
        auto& slot = fixed[pin / 2];
        const auto actual = static_cast<signed char>(value ^ (pin & 1));
        if (slot != unknown) return slot == actual;
        changed = true;
        slot = actual;
        return true;
    };
    if (!force(graph.outputs.front(), true)) return false;
    const auto first = graph.inputs + 1;
    // Bound the propagation prelude independently of the number of masked batches.
    for (unsigned pass = 0; pass < 3; ++pass) {
        changed = false;
        for (auto i = graph.nodes.size(); i-- > first;) {
            if (fixed[i] == unknown) continue;
            const auto& [op, args] = graph.nodes[i];
            const auto arity = num_args(op);
            unsigned zero = 0, one = 0;
            for (unsigned candidate = 0; candidate < (1U << arity); ++candidate) {
                const auto value = [&](std::size_t j) { return (candidate >> j) & 1; };
                if (evaluate_gate(op, value(0), value(1), value(2)) % 2 != unsigned(fixed[i])) continue;
                bool consistent = true;
                for (std::size_t j = 0; j < arity; ++j) {
                    const auto pin = args[j];
                    const auto binding = fixed[pin / 2];
                    if (binding != unknown && unsigned(binding) != (value(j) ^ (pin & 1))) {
                        consistent = false;
                        break;
                    }
                }
                if (consistent) {
                    one |= candidate;
                    zero |= ((1U << arity) - 1) ^ candidate;
                }
            }
            if (!(zero | one)) return false;
            for (std::size_t j = 0; j < arity; ++j) {
                if (((zero ^ one) & (1U << j)) && !force(args[j], (one >> j) & 1)) return false;
            }
        }
        if (!changed) break;
    }
    for (std::size_t i = 0; i < model.size(); ++i) {
        if (!model[i] && fixed[i + 1] != unknown) {
            const int var = static_cast<int>(i + 1);
            model[i] = fixed[i + 1] ? var : -var;
            ++stats.propagated_inputs;
        }
    }
    return true;
}

std::vector<Signal> output_terms(const Graph& graph) {
    std::vector<Signal> pending{graph.outputs.front()}, terms;
    std::vector<bool> seen(graph.nodes.size());
    std::size_t visited = 0;
    while (!pending.empty()) {
        const auto pin = pending.back();
        pending.pop_back();
        const auto& gate = graph.nodes[pin / 2];
        if (!(pin & 1) && gate.op == Op::conjunction) {
            if (seen[pin / 2]) continue;
            if (++visited > 1024) return {};
            seen[pin / 2] = true;
            pending.push_back(gate.args[0]);
            pending.push_back(gate.args[1]);
        } else {
            terms.push_back(pin);
        }
    }
    std::ranges::sort(terms);
    terms.erase(std::unique(terms.begin(), terms.end()), terms.end());
    if (terms.size() <= 1) terms.clear();
    return terms;
}

template<std::size_t words>
std::optional<std::vector<int>> search(const Graph& graph, std::span<const int> assumptions, PackedStats& stats,
                                       PackedLimit mode, PackedKernel kernel, bool diagnose,
                                       PackedOutput output = PackedOutput::off) {
    // Each word simulates 64 consecutive assignments to the primary inputs.
    constexpr std::size_t gate_budget = 12'000'000;
    const bool legacy = mode == PackedLimit::legacy;
    const bool timed = mode == PackedLimit::timed;
    const auto deadline = timed ? Clock::now() + std::chrono::milliseconds(200) : Clock::time_point::max();
    stats.words_per_batch = words;
    if (graph.outputs.size() != 1) {
        stats.stop = "output_count";
        return std::nullopt;
    }
    if (graph.nodes.size() > 250'000) {
        stats.stop = "nodes";
        return std::nullopt;
    }
    const std::size_t max_nodes = legacy ? 100'000 : 250'000;
    if (!diagnose && graph.inputs > 17 && assumptions.empty()) return std::nullopt;
    if (!diagnose && graph.nodes.size() > max_nodes) return std::nullopt;
    const auto support = diagnose ? input_support(graph) : std::vector<bool>{};
    stats.support = std::ranges::count(support, true) - (!support.empty() && support[0]);
    constexpr std::array<std::uint64_t, 6> columns{
        0xaaaaaaaaaaaaaaaaULL, 0xccccccccccccccccULL, 0xf0f0f0f0f0f0f0f0ULL,
        0xff00ff00ff00ff00ULL, 0xffff0000ffff0000ULL, 0xffffffff00000000ULL};
    std::vector<int> model(graph.inputs, 0);
    for (const int literal : assumptions) {
        auto& fixed = model[std::abs(literal) - 1];  // query() validated the input index.
        if (fixed == -literal) {
            stats.stop = "conflicting_assumptions";
            return std::nullopt;
        }
        fixed = literal;
    }
    if ((output == PackedOutput::propagate || output == PackedOutput::both) &&
        !propagate_output(graph, model, stats)) {
        stats.stop = "output_conflict";
        return std::nullopt;
    }
    std::vector<std::size_t> free;
    for (std::size_t i = 0; i < model.size(); ++i) {
        if (!model[i]) {
            if (timed && !support[i + 1]) {
                model[i] = -static_cast<int>(i + 1);
                continue;
            }
            free.push_back(i);
            if (!diagnose && free.size() > 17) return std::nullopt;
        }
    }
    stats.free_inputs = free.size();
    if (free.size() > 17) {
        stats.stop = "free_inputs";
        return std::nullopt;
    }
    if (graph.nodes.size() > max_nodes) {
        stats.stop = "nodes";
        return std::nullopt;
    }
    const auto assignments = std::size_t{1} << free.size();
    const auto total_words = (assignments + 63) / 64;
    const auto limit = timed ? total_words : std::min(total_words, gate_budget / graph.nodes.size());
    const bool grouped = kernel == PackedKernel::grouped || kernel == PackedKernel::wide_grouped ||
                         kernel == PackedKernel::avx2_grouped;
    const bool materialize = kernel == PackedKernel::compact || grouped;
#ifdef CIRCUIT_PACKED_AVX2
    static const bool have_avx2 = __builtin_cpu_supports("avx2");
    stats.avx2 = words == 8 && have_avx2 &&
                 (kernel == PackedKernel::avx2 || kernel == PackedKernel::avx2_grouped);
#endif
    const auto plan_start = materialize ? Clock::now() : Clock::time_point{};
    const auto plan = materialize ? make_plan(graph, grouped) : EvaluationPlan{};
    const auto terms = !materialize && (output == PackedOutput::mask || output == PackedOutput::both)
        ? output_terms(graph) : std::vector<Signal>{};
    stats.output_terms = terms.size();
    if (materialize) stats.plan_seconds = std::chrono::duration<double>(Clock::now() - plan_start).count();
    const Signal root = materialize ? plan.root : graph.outputs.front();
    stats.scratch_slots = materialize ? plan.slots : graph.nodes.size();
    std::vector<Block<words>> values(stats.scratch_slots);
    for (std::size_t i = 0; i < model.size(); ++i) values[i + 1].fill(-std::uint64_t(model[i] > 0));
    for (std::size_t i = 0; i < std::min(free.size(), columns.size()); ++i) {
        values[free[i] + 1].fill(columns[i]);
    }
    for (std::size_t block = 0; block < limit; block += words) {
        if (timed && Clock::now() >= deadline) {
            stats.stop = "time_budget";
            return std::nullopt;
        }
        const auto used = std::min(words, limit - block);
        stats.batches += used;
        stats.assignments += std::min(used * 64, assignments - block * 64);
        for (std::size_t i = columns.size(); i < free.size(); ++i) {
            for (std::size_t w = 0; w < words; ++w)
                values[free[i] + 1][w] = -std::uint64_t(((block + w) >> (i - columns.size())) & 1);
        }
        const auto eval_start = diagnose ? Clock::now() : Clock::time_point{};
        Block<words> live{};
        if (!terms.empty()) {
            std::fill_n(live.begin(), used, ~std::uint64_t{0});
            if (assignments < 64) live[0] = (std::uint64_t{1} << assignments) - 1;
            auto pos = graph.inputs + 1;
            for (const auto term : terms) {
                const auto end = std::max(pos, std::size_t(term / 2) + 1);
#ifdef CIRCUIT_PACKED_AVX2
                if constexpr (words == 8) {
                    if (stats.avx2) avx_range(values, graph, pos, end);
                }
#endif
                if (!stats.avx2) {
                    for (auto i = pos; i < end; ++i) {
                        const auto& [op, args] = graph.nodes[i];
                        execute_gate(values, i, args, op);
                    }
                }
                stats.node_visits += words * (end - pos);
                pos = end;
                for (std::size_t w = 0; w < used; ++w) live[w] &= values[term / 2][w] ^ inverted(term);
                if (std::ranges::none_of(live, [](std::uint64_t lanes) { return lanes != 0; })) break;
            }
            stats.skipped_gates += graph.nodes.size() - pos;
        } else {
        stats.node_visits += words * (graph.nodes.size() - graph.inputs - 1);
#ifdef CIRCUIT_PACKED_AVX2
        if constexpr (words == 8) {
            if (stats.avx2) avx_batch(values, graph, plan, materialize);
        }
#endif
        if (!stats.avx2 && materialize) {
            for (const auto& instruction : plan.instructions) {
                execute_gate(values, instruction.output, instruction.args, instruction.op);
            }
        } else if (!stats.avx2) {
            for (std::size_t i = graph.inputs + 1; i < graph.nodes.size(); ++i) {
                const auto& [op, args] = graph.nodes[i];
                execute_gate(values, i, args, op);
            }
        }
        }
        if (diagnose) stats.evaluation_seconds += std::chrono::duration<double>(Clock::now() - eval_start).count();
        for (std::size_t w = 0; w < used; ++w) {
            auto hits = terms.empty() ? values[root / 2][w] ^ inverted(root) : live[w];
            if (assignments < 64) hits &= (std::uint64_t{1} << assignments) - 1;
            if (!hits) continue;
            const auto assignment = 64 * (block + w) + std::countr_zero(hits);
            for (std::size_t i = 0; i < free.size(); ++i) {
                const int variable = static_cast<int>(free[i] + 1);
                model[free[i]] = (assignment >> i) & 1 ? variable : -variable;
            }
            stats.stop = "hit";
            return model;
        }
    }
    stats.stop = limit == total_words ? "exhausted" : "work_budget";
    return std::nullopt;
}
}  // namespace

std::optional<std::vector<int>> packed_witness(const Graph& graph, std::span<const int> assumptions,
                                                std::size_t& batches, bool wide) {
    PackedStats stats;
    auto witness = wide && graph.inputs >= 9
        ? search<8>(graph, assumptions, stats, PackedLimit::legacy, PackedKernel::graph, false)
        : search<1>(graph, assumptions, stats, PackedLimit::legacy, PackedKernel::graph, false);
    batches += stats.batches;
    return witness;
}

std::optional<std::vector<int>> packed_witness(const Graph& graph, std::span<const int> assumptions,
                                                PackedStats& stats, PackedLimit limit, PackedKernel kernel,
                                                PackedOutput output) {
    if (kernel >= PackedKernel::wide) return search<8>(graph, assumptions, stats, limit, kernel, true, output);
    return search<1>(graph, assumptions, stats, limit, kernel, true, output);
}
}  // namespace circuit
