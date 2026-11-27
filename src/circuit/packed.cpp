#include "circuit/circuit.hpp"

#include <algorithm>
#include <bit>
#include <chrono>
#include <cstdlib>
#include <numeric>
#include <tuple>
#include <unordered_map>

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

struct WordStep {
    std::size_t begin = 0, end = 0;
    std::array<Signal, 32> left{}, right{}, output{};
    Signal carry = 0;
    bool add = false;
};

struct WordPlan {
    std::vector<WordStep> steps;
    std::size_t rotations = 0, permutations = 0, xors = 0, additions = 0, gates = 0;
};

WordPlan make_words(const Graph& graph) {
    const auto first = graph.inputs + 1;
    const auto pair = [](Signal a, Signal b) {
        if (a > b) std::swap(a, b);
        return (std::uint64_t(a) << 32) | b;
    };
    std::unordered_map<std::uint64_t, Signal> xors;
    std::vector<std::size_t> last(graph.nodes.size());
    for (auto i = first; i < graph.nodes.size(); ++i) {
        const auto& [op, args] = graph.nodes[i];
        for (const Signal pin : args) last[pin / 2] = i;
        const auto [a, b, c] = args;
        if (op == Op::parity) {
            xors.try_emplace(pair(a & ~Signal{1}, b & ~Signal{1}),
                             static_cast<Signal>(2 * i + ((a ^ b) & 1)));
        }
    }
    last[graph.outputs.front() / 2] = graph.nodes.size();
    const auto xor_signal = [&](Signal a, Signal b) {
        const auto found = xors.find(pair(a & ~Signal{1}, b & ~Signal{1}));
        return found == xors.end() ? Signal{0} : found->second ^ ((a ^ b) & 1);
    };
    struct Carry {
        Signal a = 0, b = 0, sum = 0, next = 0;
    };
    std::vector<Carry> half, full(graph.nodes.size() * 2);
    std::vector<bool> ambiguous(full.size());
    for (auto i = first; i < graph.nodes.size(); ++i) {
        const auto& [op, args] = graph.nodes[i];
        if (op != Op::conjunction) continue;
        const auto [p, q, unused] = args;
        if (const auto sum = xor_signal(p, q)) half.push_back({p, q, sum, static_cast<Signal>(2 * i)});
        if (!(p & q & 1)) continue;
        const auto& left = graph.nodes[p / 2];
        const auto& right = graph.nodes[q / 2];
        if (left.op != Op::conjunction || right.op != Op::conjunction) continue;
        const auto match = [&](const Gate& direct, const Gate& propagate) {
            const auto [a, b, _] = direct.args;
            const auto shared = xor_signal(a, b);
            if (!shared) return;
            for (int j = 0; j < 2; ++j) {
                if (propagate.args[j] != shared) continue;
                const auto c = propagate.args[1 - j];
                if (const auto sum = xor_signal(shared, c)) {
                    const auto next = static_cast<Signal>(2 * i + 1);
                    if (full[c].next && full[c].next != next) ambiguous[c] = true;
                    full[c] = {a, b, sum, next};
                }
            }
        };
        match(left, right);
        match(right, left);
    }
    std::vector<WordStep> additions;
    for (auto bit : half) {
        WordStep step;
        step.add = true;
        step.begin = std::min(bit.sum / 2, bit.next / 2);
        for (std::size_t i = 0; i < 32 && bit.next; ++i) {
            if (std::max(bit.a / 2, bit.b / 2) >= step.begin) break;
            step.left[i] = bit.a;
            step.right[i] = bit.b;
            step.output[i] = bit.sum;
            step.end = std::max<std::size_t>(step.end, std::max(bit.sum / 2, bit.next / 2) + 1);
            if (i == 31) step.carry = bit.next;
            bit = ambiguous[bit.next] ? Carry{} : full[bit.next];
        }
        if (!step.carry) continue;
        auto output_nodes = step.output;
        for (auto& pin : output_nodes) pin /= 2;
        std::ranges::sort(output_nodes);
        if (output_nodes.front() < step.begin ||
            std::ranges::adjacent_find(output_nodes) != output_nodes.end() ||
            std::ranges::binary_search(output_nodes, step.carry / 2)) continue;
        bool closes = true;
        for (auto node = step.begin; node < step.end; ++node) {
            if (last[node] < step.end || node == step.carry / 2) continue;
            if (std::ranges::none_of(step.output, [node](Signal pin) { return pin / 2 == node; })) {
                closes = false;
                break;
            }
        }
        if (closes) additions.push_back(step);
    }
    std::ranges::sort(additions, {}, &WordStep::begin);
    WordPlan plan;
    std::size_t next = 0;
    for (std::size_t i = first; i < graph.nodes.size();) {
        while (next < additions.size() && additions[next].begin < i) ++next;
        if (next < additions.size() && additions[next].begin == i) {
            plan.steps.push_back(additions[next]);
            ++plan.additions;
            plan.gates += additions[next].end - i;
            i = additions[next++].end;
            continue;
        }
        WordStep step;
        step.begin = i;
        step.end = i + 32;
        if (step.end > graph.nodes.size()) break;
        std::size_t j = 0;
        for (; j < 32; ++j) {
            const auto& [op, args] = graph.nodes[i + j];
            if (op != Op::parity || std::max(args[0] / 2, args[1] / 2) >= i) break;
            step.left[j] = args[0];
            step.right[j] = args[1];
            step.output[j] = 2 * (i + j);
        }
        const auto permutation = [](const auto& signals) {
            std::array<Signal, 32> positions;
            std::ranges::transform(signals, positions.begin(), [](Signal pin) { return pin / 2; });
            auto sorted = positions;
            std::ranges::sort(sorted);
            for (std::size_t x = 1; x < sorted.size(); ++x) {
                if (sorted[x] != sorted[x - 1] + 1) return 0;
            }
            if (positions == sorted) return 1;
            for (std::size_t x = 1; x < positions.size(); ++x) {
                if (positions[x] != sorted.front() + (positions[0] - sorted.front() + x) % 32) return 3;
            }
            return 2;
        };
        if (j == 32) {
            const int lhs = permutation(step.left), rhs = permutation(step.right);
            if (lhs && rhs) {
                plan.steps.push_back(step);
                ++plan.xors;
                plan.rotations += (lhs == 2) + (rhs == 2);
                plan.permutations += (lhs == 3) + (rhs == 3);
                plan.gates += 32;
                i += 32;
                continue;
            }
        }
        ++i;
    }
    return plan;
}

using WordLanes = std::array<std::uint32_t, 64>;

#ifdef CIRCUIT_PACKED_AVX2
[[gnu::target("avx2")]]
void word_vector(WordLanes& a, const WordLanes& b, WordLanes& carry, bool add) {
    const auto sign = _mm256_set1_epi32(INT32_MIN);
    for (std::size_t i = 0; i < a.size(); i += 8) {
        auto* left = reinterpret_cast<__m256i*>(a.data() + i);
        const auto lhs = _mm256_loadu_si256(left);
        const auto rhs = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(b.data() + i));
        const auto result = add ? _mm256_add_epi32(lhs, rhs) : _mm256_xor_si256(lhs, rhs);
        _mm256_storeu_si256(left, result);
        if (add) {
            const auto overflow = _mm256_cmpgt_epi32(_mm256_xor_si256(lhs, sign), _mm256_xor_si256(result, sign));
            _mm256_storeu_si256(reinterpret_cast<__m256i*>(carry.data() + i),
                                _mm256_and_si256(overflow, _mm256_set1_epi32(1)));
        }
    }
}
#endif

template<std::size_t words>
void word_step(std::vector<Block<words>>& values, const WordStep& step, bool vectorized) {
    for (const auto output : step.output) values[output / 2].fill(0);
    if (step.carry) values[step.carry / 2].fill(0);
    for (std::size_t w = 0; w < words; ++w) {
        WordLanes a{}, b{}, carry{};
        for (unsigned lane = 0; lane < 64; ++lane) {
            const auto read = [&](Signal pin) {
                return static_cast<std::uint32_t>(((values[pin / 2][w] ^ inverted(pin)) >> lane) & 1);
            };
            for (unsigned i = 0; i < 32; ++i) {
                a[lane] |= read(step.left[i]) << i;
                b[lane] |= read(step.right[i]) << i;
            }
        }
#ifdef CIRCUIT_PACKED_AVX2
        if (vectorized) {
            word_vector(a, b, carry, step.add);
        } else
#else
        (void)vectorized;
#endif
        for (unsigned lane = 0; lane < 64; ++lane) {
            const auto before = a[lane];
            a[lane] = step.add ? before + b[lane] : before ^ b[lane];
            carry[lane] = a[lane] < before;
        }
        for (unsigned lane = 0; lane < 64; ++lane) {
            const auto write = [&](Signal pin, std::uint32_t bit) {
                values[pin / 2][w] |= std::uint64_t((bit ^ pin) & 1) << lane;
            };
            for (unsigned i = 0; i < 32; ++i) write(step.output[i], a[lane] >> i);
            if (step.carry) write(step.carry, carry[lane]);
        }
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
void avx_batch(WideValues& values, const Graph& graph, const EvaluationPlan& plan, bool materialize) {
    if (materialize) {
        for (const auto& instruction : plan.instructions) {
            avx_gate(values, instruction.output, instruction.args, instruction.op);
        }
    } else {
        for (std::size_t i = graph.inputs + 1; i < graph.nodes.size(); ++i) {
            const auto& [op, args] = graph.nodes[i];
            avx_gate(values, i, args, op);
        }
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

template<std::size_t words>
std::optional<std::vector<int>> search(const Graph& graph, std::span<const int> assumptions, PackedStats& stats,
                                       PackedLimit mode, PackedKernel kernel, bool diagnose) {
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
                 (kernel == PackedKernel::avx2 || kernel == PackedKernel::avx2_grouped || kernel >= PackedKernel::word);
#endif
    const bool word_kernel = kernel >= PackedKernel::word;
    const auto plan_start = materialize || word_kernel ? Clock::now() : Clock::time_point{};
    const auto plan = materialize ? make_plan(graph, grouped) : EvaluationPlan{};
    const auto word_plan = word_kernel ? make_words(graph) : WordPlan{};
    if (materialize || word_kernel)
        stats.plan_seconds = std::chrono::duration<double>(Clock::now() - plan_start).count();
    stats.word_gates = word_plan.gates;
    stats.word_xors = word_plan.xors;
    stats.word_additions = word_plan.additions;
    stats.word_rotations = word_plan.rotations;
    stats.word_permutations = word_plan.permutations;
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
        stats.node_visits += words * (graph.nodes.size() - graph.inputs - 1);
        for (std::size_t i = columns.size(); i < free.size(); ++i) {
            for (std::size_t w = 0; w < words; ++w)
                values[free[i] + 1][w] = -std::uint64_t(((block + w) >> (i - columns.size())) & 1);
        }
        const auto eval_start = diagnose ? Clock::now() : Clock::time_point{};
        if (!word_plan.steps.empty()) {
            std::size_t i = graph.inputs + 1;
            const auto evaluate_until = [&](std::size_t end) {
                for (; i < end; ++i) {
                    const auto& [op, args] = graph.nodes[i];
                    execute_gate(values, i, args, op);
                }
            };
            for (const auto& step : word_plan.steps) {
                evaluate_until(step.begin);
                word_step(values, step, stats.avx2 && kernel == PackedKernel::word_avx2);
                i = step.end;
            }
            evaluate_until(graph.nodes.size());
        } else {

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
            auto hits = values[root / 2][w] ^ -std::uint64_t(root & 1);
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
                                                PackedStats& stats, PackedLimit limit, PackedKernel kernel) {
    if (kernel >= PackedKernel::wide) return search<8>(graph, assumptions, stats, limit, kernel, true);
    return search<1>(graph, assumptions, stats, limit, kernel, true);
}
}  // namespace circuit
