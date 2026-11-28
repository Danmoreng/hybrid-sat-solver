#include "circuit/circuit.hpp"
#include "circuit/packed_codegen.hpp"
#include "circuit/packed_cuts.hpp"

#include <algorithm>
#include <bit>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <numeric>
#include <tuple>

#if (defined(__x86_64__) || defined(__i386__)) && (defined(__GNUC__) || defined(__clang__))
#include <cpuid.h>
#include <immintrin.h>
#define CIRCUIT_PACKED_X86 1
#endif

namespace circuit {
namespace {
using Clock = std::chrono::steady_clock;

using packed_detail::EvalOp;
using packed_detail::Instruction;

bool is_avx512(PackedKernel kernel) {
    return kernel == PackedKernel::avx512 || kernel == PackedKernel::avx512_grouped ||
           kernel == PackedKernel::avx512_ternary_grouped || kernel == PackedKernel::avx512vl_ternary_grouped;
}

template<typename Pins>
void schedule_local(std::vector<Signal>& order, std::size_t count, std::size_t first_gate, Pins pins, bool score_reuse) {
    std::vector<std::size_t> edges(count + 1);
    std::vector<unsigned> waiting(count);
    for (auto node : order) {
        for (auto pin : pins(node)) {
            const auto producer = pin / 2;
            if (producer < first_gate) continue;
            ++edges[producer + 1];
            ++waiting[node];
        }
    }
    std::partial_sum(edges.begin(), edges.end(), edges.begin());
    std::vector<Signal> consumers(edges.back());
    auto insertion = edges;
    for (auto node : order) {
        for (auto pin : pins(node)) {
            const auto producer = pin / 2;
            if (producer < first_gate) continue;
            consumers[insertion[producer]++] = node;
        }
    }
    std::vector<Signal> ready;
    for (auto i = order.rbegin(); i != order.rend(); ++i) {
        if (!waiting[*i]) ready.push_back(*i);
    }
    std::vector<std::size_t> remaining, touched;
    if (score_reuse) {
        remaining.resize(count);
        touched.resize(count);
        for (auto node : order) remaining[node] = edges[node + 1] - edges[node];
    }
    order.clear();
    while (!ready.empty()) {
        auto choice = ready.size() - 1;
        const auto step = order.size() + 1;
        if (score_reuse) {
            constexpr std::size_t window = 12;
            unsigned best = 0;
            for (std::size_t i = ready.size(); i-- > ready.size() - std::min(ready.size(), window);) {
                unsigned score = 0;
                for (const auto pin : pins(ready[i])) {
                    const auto source = pin / 2;
                    if (source < first_gate) continue;
                    if (remaining[source] == 1) score += 3;
                    const auto age = step - touched[source];
                    score += (age <= 4) ? 2 : (age <= 16) ? 1 : 0;
                }
                if (score > best) {
                    best = score;
                    choice = i;
                }
            }
        }
        const auto node = ready[choice];
        ready[choice] = ready.back();
        ready.pop_back();
        order.push_back(node);
        if (score_reuse) {
            touched[node] = step;
            for (const auto pin : pins(node)) {
                const auto source = pin / 2;
                if (source < first_gate) continue;
                touched[source] = step;
                --remaining[source];
            }
        }
        for (auto edge = edges[node]; edge < edges[node + 1]; ++edge) {
            const auto user = consumers[edge];
            if (!--waiting[user]) ready.push_back(user);
        }
    }
}

struct EvaluationPlan {
    std::vector<Instruction> instructions;
    Signal root = 0;
    std::size_t slots = 0;
};

EvaluationPlan make_plan(const Graph& graph, bool grouped, std::span<const RecoveredTernary> fused,
                         PackedFusion aig_fusion, PackedOrder ordering, const PackedPolicy& policy, PackedStats& stats) {
    const auto first_gate = graph.inputs + 1;
    std::vector<const RecoveredTernary*> replacement;
    std::vector<bool> omit;
    if (!fused.empty()) {
        replacement.resize(graph.nodes.size());
        omit.resize(graph.nodes.size());
        for (const auto& gate : fused) {
            const auto node = gate.output / 2;
            replacement[node] = &gate;
            // Recovery appends these private intermediates immediately before the result.
            omit[node - 1] = true;
            if (gate.operation == PackedFusion::majority) {
                omit[node - 2] = true;
                ++stats.fused_majority;
            } else {
                ++stats.fused_parity3;
            }
        }
    }
    packed_detail::AigCover aig;
    if (aig_fusion != PackedFusion::off) {
        const auto start = Clock::now();
        aig = packed_detail::cover_aig(graph, aig_fusion, policy, stats);
        stats.aig_cut_seconds = std::chrono::duration<double>(Clock::now() - start).count();
    }
    struct Operation {
        EvalOp op;
        std::array<Signal, 3> pins;
        std::uint8_t truth = 0;
    };
    const auto operation = [&](Signal node) -> Operation {
        if (!aig.replacements.empty()) {
            const auto& gate = aig.replacements[node];
            if (gate.operation == PackedFusion::select) return {EvalOp::select, gate.pins};
            if (gate.operation == PackedFusion::lut3) return {EvalOp::lut3, gate.pins, gate.truth};
            if (gate.operation != PackedFusion::off) {
                const auto op = gate.operation == PackedFusion::majority ? EvalOp::majority : EvalOp::parity3;
                return {op, gate.pins};
            }
        }
        if (!replacement.empty()) {
            if (const auto* gate = replacement[node]) {
                const auto op = gate->operation == PackedFusion::majority ? EvalOp::majority : EvalOp::parity3;
                return {op, gate->pins};
            }
        }
        const auto& [op, pins] = graph.nodes[node];
        return {static_cast<EvalOp>(op), pins};
    };
    std::vector<Signal> order;
    order.reserve(graph.nodes.size() - first_gate);
    for (std::size_t node = first_gate; node < graph.nodes.size(); ++node) {
        if ((omit.empty() || !omit[node]) && (aig.live.empty() || aig.live[node]))
            order.push_back(static_cast<Signal>(node));
    }
    if (ordering == PackedOrder::locality || ordering == PackedOrder::reuse) {
        schedule_local(order, graph.nodes.size(), first_gate, [&](Signal node) { return operation(node).pins; },
                       ordering == PackedOrder::reuse);
    } else if (ordering == PackedOrder::grouped || (ordering == PackedOrder::automatic && grouped)) {
        std::vector<unsigned> depth(graph.nodes.size());
        for (const Signal node : order) {
            const auto [a, b, c] = operation(node).pins;
            depth[node] = 1 + std::max({depth[a / 2], depth[b / 2], depth[c / 2]});
        }
        std::ranges::sort(order, {}, [&](Signal node) {
            return std::tuple{depth[node], operation(node).op, node};
        });
    }
    std::vector<std::size_t> last(graph.nodes.size());
    for (std::size_t i = 0; i < order.size(); ++i) {
        for (const Signal pin : operation(order[i]).pins) last[pin / 2] = i + 1;
    }
    last[graph.outputs.front() / 2] = order.size() + 1;
    EvaluationPlan plan;
    std::vector<Signal> aliases(graph.nodes.size()), available;
    std::iota(aliases.begin(), aliases.begin() + first_gate, Signal{0});
    plan.slots = first_gate;
    plan.instructions.reserve(order.size());
    const auto translate = [&](Signal signal) { return 2 * aliases[signal / 2] + (signal & 1); };
    const auto release_slot = [&](Signal slot) {
        available.push_back(slot);
        if (policy.lowest_scratch_slot) std::push_heap(available.begin(), available.end(), std::greater<>{});
    };
    const auto take_slot = [&]() {
        if (available.empty()) return static_cast<Signal>(plan.slots++);
        if (policy.lowest_scratch_slot) std::pop_heap(available.begin(), available.end(), std::greater<>{});
        const auto slot = available.back();
        available.pop_back();
        return slot;
    };
    for (std::size_t i = 0; i < order.size(); ++i) {
        const auto node = order[i];
        const auto [op, args, truth] = operation(node);
        const std::array pins{translate(args[0]), translate(args[1]), translate(args[2])};
        for (const Signal pin : args) {
            const auto source = pin / 2;
            if (source >= first_gate && last[source] == i + 1) {
                release_slot(aliases[source]);
                last[source] = 0;
            }
        }
        const auto slot = take_slot();
        aliases[node] = slot;
        plan.instructions.push_back({op, slot, pins, last[node] == i + 2, truth});
        if (!last[node]) release_slot(slot);
    }
    plan.root = translate(graph.outputs.front());
    return plan;
}

void measure_reuse(const EvaluationPlan& plan, PackedStats& stats) {
    std::vector<std::size_t> written(plan.slots);
    for (std::size_t i = 0; i < plan.instructions.size(); ++i) {
        const auto& instruction = plan.instructions[i];
        const auto step = i + 1;
        for (const auto pin : instruction.args) {
            const auto previous = written[pin / 2];
            if (!previous) continue;
            const auto distance = step - previous;
            stats.reuse_distance[0] += distance == 1;
            stats.reuse_distance[1] += distance <= 4;
            stats.reuse_distance[2] += distance <= 16;
        }
        written[instruction.output] = step;
    }
}

constexpr std::uint64_t inverted(Signal pin) { return -std::uint64_t(pin & 1); }
constexpr std::uint64_t low_mask(std::size_t count) {
    return count == 64 ? ~std::uint64_t{0} : (std::uint64_t{1} << count) - 1;
}

template<std::size_t words>
struct alignas(words * sizeof(std::uint64_t)) Block : std::array<std::uint64_t, words> {};

static_assert(sizeof(Block<8>) == 64 && alignof(Block<8>) == 64);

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

std::uint64_t evaluate_lut3(std::uint8_t truth, std::uint64_t a, std::uint64_t b, std::uint64_t c) {
    const auto mask = [&](unsigned bit) { return -std::uint64_t((truth >> bit) & 1); };
    const auto pair = [&](unsigned bit) { return (a & mask(bit + 1)) | (~a & mask(bit)); };
    const auto half = [&](unsigned bit) { return (b & pair(bit + 2)) | (~b & pair(bit)); };
    return (c & half(4)) | (~c & half(0));
}

template<bool fused, bool generic = false, std::size_t words>
void execute_instruction(std::vector<Block<words>>& values, const Instruction& instruction) {
    const auto op = instruction.op;
    const auto out = instruction.output;
    const auto& pins = instruction.args;
    if constexpr (generic) {
        if (op == EvalOp::lut3) {
            const auto [a, b, c] = pins;
            for (std::size_t w = 0; w < words; ++w) {
                values[out][w] = evaluate_lut3(instruction.truth, values[a / 2][w] ^ inverted(a),
                                               values[b / 2][w] ^ inverted(b), values[c / 2][w] ^ inverted(c));
            }
            return;
        }
    }
    if constexpr (fused) {
        if (op == EvalOp::majority || op == EvalOp::parity3) {
            const auto [a, b, c] = pins;
            for (std::size_t w = 0; w < words; ++w) {
                const auto x = values[a / 2][w] ^ inverted(a);
                const auto y = values[b / 2][w] ^ inverted(b);
                const auto z = values[c / 2][w] ^ inverted(c);
                values[out][w] = op == EvalOp::majority ? (x & y) | ((x | y) & z) : x ^ y ^ z;
            }
            return;
        }
    }
    execute_gate(values, out, pins, static_cast<Op>(op));
}

#ifdef CIRCUIT_PACKED_X86
using WideValues = std::vector<Block<8>>;

bool avx512_state_enabled() {
    unsigned eax, ebx, ecx, edx;
    if (!__get_cpuid(1, &eax, &ebx, &ecx, &edx) || !(ecx & bit_OSXSAVE)) return false;
    unsigned xcr0, high;
    asm("xgetbv" : "=a"(xcr0), "=d"(high) : "c"(0));
    constexpr unsigned zmm_state = (1U << 1) | (1U << 2) | (1U << 5) | (1U << 6) | (1U << 7);
    return (xcr0 & zmm_state) == zmm_state;
}

[[gnu::target("avx2")]]
__m256i load_pin(const WideValues& values, Signal pin, std::size_t offset) {
    const auto* ptr = values[pin / 2].data() + offset;
    return _mm256_xor_si256(_mm256_loadu_si256(reinterpret_cast<const __m256i*>(ptr)),
                            _mm256_set1_epi64x(-std::int64_t(pin & 1)));
}

template<bool fold_parity, bool fused>
[[gnu::target("avx2")]]
void avx_gate(WideValues& values, std::size_t output, std::array<Signal, 3> pins, EvalOp op) {
    for (std::size_t offset = 0; offset < 8; offset += 4) {
        if constexpr (fused) {
            if (op == EvalOp::majority || op == EvalOp::parity3) {
                const auto a = load_pin(values, pins[0], offset);
                const auto b = load_pin(values, pins[1], offset);
                const auto c = load_pin(values, pins[2], offset);
                const auto result = op == EvalOp::majority
                    ? _mm256_or_si256(_mm256_and_si256(a, b), _mm256_and_si256(_mm256_or_si256(a, b), c))
                    : _mm256_xor_si256(_mm256_xor_si256(a, b), c);
                _mm256_storeu_si256(reinterpret_cast<__m256i*>(values[output].data() + offset), result);
                continue;
            }
        }
        if constexpr (fold_parity) {
            if (op == EvalOp::parity) {
                const auto* a = values[pins[0] / 2].data() + offset;
                const auto* b = values[pins[1] / 2].data() + offset;
                const auto value = _mm256_xor_si256(_mm256_loadu_si256(reinterpret_cast<const __m256i*>(a)),
                                                     _mm256_loadu_si256(reinterpret_cast<const __m256i*>(b)));
                const auto invert = -std::int64_t((pins[0] ^ pins[1]) & 1);
                _mm256_storeu_si256(reinterpret_cast<__m256i*>(values[output].data() + offset),
                                    _mm256_xor_si256(value, _mm256_set1_epi64x(invert)));
                continue;
            }
        }
        const auto left = load_pin(values, pins[0], offset);
        const auto right = load_pin(values, pins[1], offset);
        const auto result = op == EvalOp::conjunction ? _mm256_and_si256(left, right)
            : op == EvalOp::parity ? _mm256_xor_si256(left, right)
            : _mm256_or_si256(_mm256_and_si256(left, right),
                              _mm256_andnot_si256(left, load_pin(values, pins[2], offset)));
        _mm256_storeu_si256(reinterpret_cast<__m256i*>(values[output].data() + offset), result);
    }
}

template<bool fold_parity, bool fused = false>
[[gnu::target("avx2")]]
void avx_batch(WideValues& values, const Graph& graph, const EvaluationPlan& plan, bool materialize) {
    if (materialize) {
        for (const auto& instruction : plan.instructions) {
            avx_gate<fold_parity, fused>(values, instruction.output, instruction.args, instruction.op);
        }
    } else {
        for (std::size_t i = graph.inputs + 1; i < graph.nodes.size(); ++i) {
            const auto& [op, args] = graph.nodes[i];
            avx_gate<fold_parity, false>(values, i, args, static_cast<EvalOp>(op));
        }
    }
}

[[gnu::target("avx512f")]]
__m512i load_pin_512(const WideValues& values, Signal pin) {
    return _mm512_xor_si512(_mm512_loadu_si512(values[pin / 2].data()),
                            _mm512_set1_epi64(-std::int64_t(pin & 1)));
}

template<bool ternary, bool fold_parity, bool fused>
[[gnu::target("avx512f")]]
void avx512_gate(WideValues& values, std::size_t output, const std::array<Signal, 3>& pins, EvalOp op) {
    if constexpr (fused) {
        if (op == EvalOp::majority || op == EvalOp::parity3) {
            const auto a = load_pin_512(values, pins[0]), b = load_pin_512(values, pins[1]);
            const auto c = load_pin_512(values, pins[2]);
            const auto result = op == EvalOp::majority ? _mm512_ternarylogic_epi64(a, b, c, 0xe8)
                                                       : _mm512_ternarylogic_epi64(a, b, c, 0x96);
            _mm512_storeu_si512(values[output].data(), result);
            return;
        }
    }
    if constexpr (fold_parity) {
        if (op == EvalOp::parity) {
            const auto left = _mm512_loadu_si512(values[pins[0] / 2].data());
            const auto right = _mm512_loadu_si512(values[pins[1] / 2].data());
            // 0xc3 gives the complement of a XOR b, independent of its third input.
            const auto result = (pins[0] ^ pins[1]) & 1
                ? _mm512_ternarylogic_epi64(left, right, left, 0xc3) : _mm512_xor_si512(left, right);
            _mm512_storeu_si512(values[output].data(), result);
            return;
        }
    }
    auto left = load_pin_512(values, pins[0]);
    auto right = load_pin_512(values, pins[1]);
    // Preserve the AVX2 operation boundaries for the register-width comparison.
    asm("" : "+v"(left), "+v"(right));
    __m512i result;
    if (op == EvalOp::conjunction) {
        result = _mm512_and_si512(left, right);
    } else if (op == EvalOp::parity) {
        result = _mm512_xor_si512(left, right);
    } else {
        auto third = load_pin_512(values, pins[2]);
        asm("" : "+v"(third));
        if constexpr (ternary) {
            // For a=0 select c at indices 1,3. For a=1 select b at indices 6,7.
            result = _mm512_ternarylogic_epi64(left, right, third, 0xca);
        } else {
            auto selected_right = _mm512_and_si512(left, right);
            auto selected_third = _mm512_andnot_si512(left, third);
            asm("" : "+v"(selected_right), "+v"(selected_third));
            result = _mm512_or_si512(selected_right, selected_third);
        }
    }
    _mm512_storeu_si512(values[output].data(), result);
}

template<bool ternary, bool fold_parity, bool fused = false>
[[gnu::target("avx512f")]]
void avx512_batch(WideValues& values, const Graph& graph, const EvaluationPlan& plan, bool materialize) {
    if (materialize) {
        for (const auto& instruction : plan.instructions) {
            avx512_gate<ternary, fold_parity, fused>(values, instruction.output, instruction.args, instruction.op);
        }
    } else {
        for (std::size_t i = graph.inputs + 1; i < graph.nodes.size(); ++i) {
            const auto& [op, args] = graph.nodes[i];
            avx512_gate<ternary, fold_parity, false>(values, i, args, static_cast<EvalOp>(op));
        }
    }
}

template<bool fused>
[[gnu::target("avx2,avx512f,avx512vl")]]
void avx512vl_batch(WideValues& values, const EvaluationPlan& plan) {
    for (const auto& instruction : plan.instructions) {
        const auto op = instruction.op;
        const auto output = instruction.output;
        const auto& pins = instruction.args;
        for (std::size_t offset = 0; offset < 8; offset += 4) {
            auto left = load_pin(values, pins[0], offset);
            auto right = load_pin(values, pins[1], offset);
            asm("" : "+v"(left), "+v"(right));
            if constexpr (fused) {
                if (op == EvalOp::majority || op == EvalOp::parity3) {
                    const auto third = load_pin(values, pins[2], offset);
                    const auto result = op == EvalOp::majority
                        ? _mm256_ternarylogic_epi64(left, right, third, 0xe8)
                        : _mm256_ternarylogic_epi64(left, right, third, 0x96);
                    _mm256_storeu_si256(reinterpret_cast<__m256i*>(values[output].data() + offset), result);
                    continue;
                }
            }
            const auto result = op == EvalOp::conjunction ? _mm256_and_si256(left, right)
                : op == EvalOp::parity ? _mm256_xor_si256(left, right)
                : _mm256_ternarylogic_epi64(left, right, load_pin(values, pins[2], offset), 0xca);
            _mm256_storeu_si256(reinterpret_cast<__m256i*>(values[output].data() + offset), result);
        }
    }
}
#endif

template<std::size_t words>
std::optional<std::vector<int>> search(const Graph& graph, std::span<const int> assumptions, PackedStats& stats,
                                       PackedLimit mode, PackedKernel kernel, bool diagnose,
                                       const PackedPolicy& policy = {},
                                       std::span<const RecoveredTernary> fused = {}) {
    // Each word simulates 64 consecutive assignments to the primary inputs.
    constexpr std::size_t gate_budget = 12'000'000;
    const bool legacy = mode == PackedLimit::legacy;
    const bool adaptive = mode == PackedLimit::adaptive;
    const bool timed = mode >= PackedLimit::timed;
    const auto& interval = policy.interval;
    stats.requested_kernel = kernel;
    stats.search_order = policy.search_order;
    const bool production_interval = interval && policy.interval_production_policy;
    const auto started = timed || policy.progress ? Clock::now() : Clock::time_point{};
    const bool ryzen_frontier = adaptive && policy.ryzen_profile && graph.nodes.size() >= 30'000;
    const auto profile_support = ryzen_frontier ? 26 : 20;
    const auto support_limit = std::min(policy.max_free_inputs.value_or(
        policy.frontier_deadline ? PackedPolicy::supported_free_inputs : profile_support),
        PackedPolicy::supported_free_inputs);
    stats.max_free_inputs = adaptive ? support_limit : 17;
    auto deadline = Clock::time_point::max();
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
        stats.fixed_inputs += fixed == 0;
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
    const auto apply_budget = [&](bool frontier) {
        stats.frontier_budget = frontier;
        auto budget = timed ? PackedPolicy::min_budget_ms : 0;
        if (adaptive) {
            std::size_t ordinary = PackedPolicy::default_budget_ms;
            if (ryzen_frontier && free.size() > 20) {
                constexpr std::array<std::size_t, 6> ceilings{5000, 5000, 5000, 7000, 15000, 15000};
                ordinary = ceilings[std::min(free.size(), std::size_t{26}) - 21];
            }
            if (frontier) {
                budget = policy.max_budget_ms.value_or(PackedPolicy::supported_budget_ms);
            } else if (policy.frontier_deadline) {
                budget = std::min(ordinary, policy.max_budget_ms.value_or(ordinary));
                stats.max_free_inputs = std::min(support_limit, static_cast<std::size_t>(profile_support));
            } else {
                budget = policy.max_budget_ms.value_or(ordinary);
            }
            budget = std::clamp(budget, PackedPolicy::min_budget_ms, PackedPolicy::supported_budget_ms);
        }
        const auto& wall = frontier ? policy.frontier_deadline : policy.search_deadline;
        if (adaptive && wall && !interval) {
            const auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(*wall - started).count();
            budget = std::min(budget, static_cast<std::size_t>(std::max(std::chrono::milliseconds::rep{0}, remaining)));
        }
        stats.budget_ms = stats.budget_limit_ms = budget;
        if (timed) deadline = started + std::chrono::milliseconds(budget);
        if (timed && budget < PackedPolicy::min_budget_ms) stats.stop = "wall_limit";
        else if (free.size() > stats.max_free_inputs) stats.stop = "free_inputs";
        return stats.stop.empty();
    };
    if ((!policy.frontier_deadline || free.size() > support_limit) && !apply_budget(false)) return std::nullopt;
    if (graph.nodes.size() > max_nodes) {
        stats.stop = "nodes";
        return std::nullopt;
    }
    const auto assignments = std::size_t{1} << free.size();
    const auto total_words = (assignments + 63) / 64;
    if (interval && (interval->begin >= assignments || interval->count > assignments - interval->begin ||
                     interval->count == 0)) {
        stats.stop = "interval_out_of_range";
        return std::nullopt;
    }
    // Counter bits address the same free inputs during filling and witness reconstruction.
    if (policy.search_order == PackedSearchOrder::bit_reversed) std::ranges::reverse(free);
    if (diagnose) stats.counter_inputs = free;
    const auto first_assignment = interval ? interval->begin : 0;
    const auto end_assignment = interval ? interval->begin + interval->count : assignments;
    const auto first_block = first_assignment / (64 * words) * words;
    const auto limit = interval ? (end_assignment + 63) / 64
        : timed ? total_words : std::min(total_words, gate_budget / graph.nodes.size());
#ifdef CIRCUIT_PACKED_X86
    static const bool have_avx2 = __builtin_cpu_supports("avx2");
    static const bool have_avx512 = __builtin_cpu_supports("avx512f") && avx512_state_enabled();
    static const bool have_avx512vl = __builtin_cpu_supports("avx512vl");
#endif
    auto codegen = policy.codegen;
    if (codegen == PackedCodegen::automatic) {
        codegen = PackedCodegen::off;
#ifdef CIRCUIT_PACKED_CODEGEN
        std::size_t codegen_support = 26;
        if (policy.frontier_deadline || production_interval) {
            // The fused frontier profiles repay code generation earlier on large circuits.
            if (policy.aig_fusion != PackedFusion::off) codegen_support = 20;
            else if (!fused.empty()) codegen_support = 18;
        }
        if (policy.early_aig_codegen) codegen_support = 18;
        if (adaptive && free.size() >= codegen_support && graph.nodes.size() >= 60'000) {
            const bool choose_avx512 = (kernel == PackedKernel::adaptive || is_avx512(kernel)) &&
                                       have_avx512 && !policy.disable_avx512;
            codegen = choose_avx512 ? PackedCodegen::avx512 : PackedCodegen::avx2;
        }
#endif
    }
    if (kernel == PackedKernel::adaptive) {
        kernel = free.size() >= 15 && graph.nodes.size() >= 60'000 ? PackedKernel::avx2_grouped : PackedKernel::avx2;
#ifdef CIRCUIT_PACKED_CODEGEN
        if (codegen == PackedCodegen::avx512 && have_avx512 && !policy.disable_avx512) {
            kernel = PackedKernel::avx512_ternary_grouped;
        }
#endif
    }
    const bool ternary = kernel == PackedKernel::avx512_ternary_grouped;
    const bool narrow_ternary = kernel == PackedKernel::avx512vl_ternary_grouped;
    const bool grouped = kernel == PackedKernel::grouped || kernel == PackedKernel::wide_grouped ||
                         kernel == PackedKernel::avx2_grouped || kernel == PackedKernel::avx512_grouped ||
                         ternary || narrow_ternary;
    const bool request_avx2 = kernel == PackedKernel::avx2 || kernel == PackedKernel::avx2_grouped;
    const bool request_avx512 = is_avx512(kernel);
#ifdef CIRCUIT_PACKED_X86
    stats.avx2 = words == 8 && have_avx2 && request_avx2;
    stats.avx512 = words == 8 && have_avx512 && request_avx512 && !policy.disable_avx512 &&
                   (!narrow_ternary || (have_avx2 && have_avx512vl));
#endif
#ifdef CIRCUIT_PACKED_CODEGEN
    const bool compile_code = (codegen == PackedCodegen::avx512 && stats.avx512) ||
                              (codegen == PackedCodegen::avx2 && stats.avx2);
#else
    constexpr bool compile_code = false;
#endif
    // Reserve the longer allowance for wide searches with a viable generated route.
    const bool frontier = adaptive && policy.frontier_deadline && !interval && free.size() >= 27 &&
                          graph.nodes.size() >= 60'000 && compile_code;
    if (policy.frontier_deadline && !apply_budget(frontier)) return std::nullopt;
    const auto aig_fusion = (interval && !production_interval) ||
                            (adaptive && free.size() >= 18 && graph.nodes.size() >= 30'000)
        ? policy.aig_fusion : PackedFusion::off;
    // Short searches and ordinary callers keep the existing setup cost.
    const bool tuned_codegen = compile_code && codegen == PackedCodegen::avx512 && policy.ryzen_profile &&
                               free.size() >= 26 && graph.nodes.size() >= 60'000;
    auto plan_order = compile_code ? policy.order : PackedOrder::automatic;
    if (plan_order == PackedOrder::automatic) {
        if (tuned_codegen) plan_order = PackedOrder::reuse;
        else if (compile_code && policy.ryzen_profile && policy.codegen_forward && codegen == PackedCodegen::avx512) {
            plan_order = PackedOrder::locality;
        }
    }
    const bool materialize = kernel == PackedKernel::compact || grouped || !fused.empty() || compile_code ||
                             aig_fusion != PackedFusion::off;
    if (materialize) {
        stats.gate_schedule = plan_order == PackedOrder::automatic
            ? (grouped ? PackedOrder::grouped : PackedOrder::source) : plan_order;
    }
    bool simd = stats.avx2 || stats.avx512;
    stats.folded_parity = policy.fold_parity && (stats.avx2 || (stats.avx512 && !narrow_ternary));
    stats.isa_fallback = (request_avx2 || request_avx512) && !simd;
    if (stats.isa_fallback) kernel = grouped ? PackedKernel::wide_grouped : PackedKernel::wide;
    const auto plan_start = materialize ? Clock::now() : Clock::time_point{};
    const auto plan = materialize ? make_plan(graph, grouped, fused, aig_fusion, plan_order, policy, stats) : EvaluationPlan{};
    if (interval && plan_order != PackedOrder::automatic) measure_reuse(plan, stats);
    const bool native_ternary_plan = stats.fused_majority || stats.fused_parity3 || stats.aig_luts_applied;
    stats.scratch_slots = materialize ? plan.slots : graph.nodes.size();
    stats.plan_gates = materialize ? plan.instructions.size() : graph.nodes.size() - graph.inputs - 1;
#ifdef CIRCUIT_PACKED_CODEGEN
    packed_detail::GeneratedCode generated;
    if (compile_code && (codegen == PackedCodegen::avx512 || stats.aig_luts_applied == 0)) {
        const auto code_start = Clock::now();
        auto emission = policy;
        if (tuned_codegen) {
            emission.codegen_forward = true;
            if (!emission.codegen_residents) emission.codegen_residents = 28;
            if (!emission.codegen_bases) emission.codegen_bases = 8;
        }
        stats.generated_bytes = generated.build(plan.instructions, plan.root / 2, codegen, emission, stats);
        stats.codegen_seconds = std::chrono::duration<double>(Clock::now() - code_start).count();
    }
#endif
    const bool scalar_luts = stats.aig_luts_applied != 0 && !stats.generated_bytes;
    if (scalar_luts && simd) {
        stats.avx2 = stats.avx512 = simd = false;
        stats.folded_parity = false;
        stats.isa_fallback = true;
        kernel = grouped ? PackedKernel::wide_grouped : PackedKernel::wide;
    }
    if (frontier && !stats.generated_bytes && !apply_budget(false)) return std::nullopt;
    if (materialize) stats.plan_seconds = std::chrono::duration<double>(Clock::now() - plan_start).count();
    const Signal root = materialize ? plan.root : graph.outputs.front();
    std::vector<Block<words>> values(stats.scratch_slots);
    stats.scratch_mod64 = reinterpret_cast<std::uintptr_t>(values.data()) % 64;
    for (std::size_t i = 0; i < model.size(); ++i) values[i + 1].fill(-std::uint64_t(model[i] > 0));
    for (std::size_t i = 0; i < std::min(free.size(), columns.size()); ++i) {
        values[free[i] + 1].fill(columns[i]);
    }
    const auto fill_input_words = [&](std::size_t block) {
        for (std::size_t i = columns.size(); i < free.size(); ++i) {
            for (std::size_t w = 0; w < words; ++w)
                values[free[i] + 1][w] = -std::uint64_t(((block + w) >> (i - columns.size())) & 1);
        }
    };
    constexpr std::size_t first_group_bit = columns.size() + std::countr_zero(words);
    const bool tiny_plan = stats.plan_gates <= 2048;
    auto loop = policy.loop;
    if (loop == PackedLoop::automatic) {
        loop = policy.ryzen_profile && tiny_plan && free.size() > first_group_bit ? PackedLoop::batched
                                                                                : PackedLoop::original;
    }
    const bool incremental = loop != PackedLoop::original;
    const bool batch_clock = loop == PackedLoop::batched && tiny_plan;
    if (incremental) fill_input_words(first_block);
    auto next_progress = started + std::chrono::seconds(3);
    for (std::size_t block = first_block; block < limit; block += words) {
        const auto group = (block - first_block) / words;
        const bool sample = policy.profile_loop && (group & 63) == 0;
        if (timed && !interval && (!batch_clock || (group & 7) == 0)) {
            const auto begin = sample ? Clock::now() : Clock::time_point{};
            const auto now = Clock::now();
            if (policy.profile_loop) {
                ++stats.deadline_checks;
                if (sample) stats.deadline_read_ns += std::chrono::duration_cast<std::chrono::nanoseconds>(now - begin).count();
            }
            if (now >= deadline) {
                stats.stop = "time_budget";
                return std::nullopt;
            }
        }
        const auto used = std::min(words, limit - block);
        stats.batches += used;
        stats.assignments += std::min((block + used) * 64, end_assignment) - std::max(block * 64, first_assignment);
        stats.executed_kernel = kernel;
        stats.node_visits += words * stats.plan_gates;
        const auto input_start = sample ? Clock::now() : Clock::time_point{};
        if (!incremental) {
            fill_input_words(block);
        } else if (group != 0) {
            // Within a vector group the low lane bits are constant from group to group.
            // Advance the remaining bits using the binary counter's changed positions.
            const auto index = block / words;
            auto changed = index ^ (index - 1);
            while (changed) {
                const auto bit = std::countr_zero(changed);
                if (first_group_bit + bit >= free.size()) break;
                values[free[first_group_bit + bit] + 1].fill(-std::uint64_t((index >> bit) & 1));
                changed &= changed - 1;
            }
        }
        if (sample) {
            ++stats.loop_timing_samples;
            stats.input_update_ns += std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - input_start).count();
        }
        const auto eval_start = diagnose ? Clock::now() : Clock::time_point{};
#ifdef CIRCUIT_PACKED_X86
        if constexpr (words == 8) {
            const auto evaluate_simd = [&]<bool native_ternary>() {
                if (stats.avx2) {
                    if (stats.folded_parity) avx_batch<true, native_ternary>(values, graph, plan, materialize);
                    else avx_batch<false, native_ternary>(values, graph, plan, materialize);
                }
                if (stats.avx512) {
                    if (narrow_ternary) avx512vl_batch<native_ternary>(values, plan);
                    else if (ternary) {
                        if (stats.folded_parity) avx512_batch<true, true, native_ternary>(values, graph, plan, materialize);
                        else avx512_batch<true, false, native_ternary>(values, graph, plan, materialize);
                    } else {
                        if (stats.folded_parity) avx512_batch<false, true, native_ternary>(values, graph, plan, materialize);
                        else avx512_batch<false, false, native_ternary>(values, graph, plan, materialize);
                    }
                }
            };
#ifdef CIRCUIT_PACKED_CODEGEN
            if (stats.generated_bytes) {
                generated.evaluate(values.front().data());
            } else
#endif
            if (!native_ternary_plan) {
                evaluate_simd.template operator()<false>();
            } else {
                evaluate_simd.template operator()<true>();
            }
        }
#endif
        if (!simd && materialize) {
            if (!native_ternary_plan) {
                for (const auto& instruction : plan.instructions) execute_instruction<false>(values, instruction);
            } else if (scalar_luts) {
                for (const auto& instruction : plan.instructions) execute_instruction<true, true>(values, instruction);
            } else {
                for (const auto& instruction : plan.instructions) execute_instruction<true>(values, instruction);
            }
        } else if (!simd) {
            for (std::size_t i = graph.inputs + 1; i < graph.nodes.size(); ++i) {
                const auto& [op, args] = graph.nodes[i];
                execute_gate(values, i, args, op);
            }
        }
        if (diagnose) stats.evaluation_seconds += std::chrono::duration<double>(Clock::now() - eval_start).count();
        if (policy.progress && stats.batches % 65536 == 0 && Clock::now() >= next_progress) {
            const auto now = Clock::now();
            const auto elapsed = std::chrono::duration<double>(now - started).count();
            std::fprintf(stderr, "c packed_progress seconds=%.3f assignments=%zu eval_seconds=%.3f\n",
                         elapsed, stats.assignments, stats.evaluation_seconds);
            next_progress = now + std::chrono::seconds(3);
        }
        if (adaptive && !interval && stats.batches >= 32 && !stats.forecast_seconds && stats.evaluation_seconds > 0) {
            stats.sampled_assignments_per_second = stats.assignments / stats.evaluation_seconds;
            stats.forecast_seconds = assignments / stats.sampled_assignments_per_second;
            if (!policy.fixed_budget || (policy.frontier_deadline && !stats.frontier_budget)) {
                double estimate_ms = stats.forecast_seconds * 1500 + 20 + stats.plan_seconds * 1000;
                if (policy.search_deadline || policy.frontier_deadline) {
                    const auto elapsed = std::chrono::duration<double, std::milli>(Clock::now() - started).count();
                    const auto remaining = (assignments - stats.assignments) / stats.sampled_assignments_per_second;
                    estimate_ms = elapsed + remaining * 1500 + 20;
                }
                stats.budget_ms = static_cast<std::size_t>(std::clamp(estimate_ms,
                    static_cast<double>(PackedPolicy::min_budget_ms), static_cast<double>(stats.budget_limit_ms)));
                deadline = started + std::chrono::milliseconds(stats.budget_ms);
            }
        }
        for (std::size_t w = 0; w < used; ++w) {
            auto hits = values[root / 2][w] ^ -std::uint64_t(root & 1);
            if (interval) {
                const auto word_start = (block + w) * 64;
                if (word_start + 64 <= first_assignment) continue;
                const auto lower = std::max(first_assignment, word_start) - word_start;
                const auto upper = std::min(end_assignment - word_start, std::size_t{64});
                hits &= low_mask(upper) & ~low_mask(lower);
                stats.interval_hits += std::popcount(hits);
                stats.interval_checksum = (stats.interval_checksum ^ hits) * 0x100000001b3ULL;
                continue;
            }
            if (assignments < 64) hits &= low_mask(assignments);
            if (!hits) continue;
            const auto assignment = 64 * (block + w) + std::countr_zero(hits);
            for (std::size_t i = 0; i < free.size(); ++i) {
                const int variable = static_cast<int>(free[i] + 1);
                model[free[i]] = (assignment >> i) & 1 ? variable : -variable;
            }
            stats.witness_counter = assignment;
            stats.stop = "hit";
            return model;
        }
    }
    stats.stop = interval ? "interval" : limit == total_words ? "exhausted" : "work_budget";
    return std::nullopt;
}
}  // namespace

bool packed_avx512_codegen_available() {
#if defined(CIRCUIT_PACKED_CODEGEN) && defined(CIRCUIT_PACKED_X86)
    static const bool available = __builtin_cpu_supports("avx512f") && avx512_state_enabled();
    return available;
#else
    return false;
#endif
}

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
                                                const PackedPolicy& policy,
                                                std::span<const RecoveredTernary> fused) {
    if (kernel >= PackedKernel::wide) return search<8>(graph, assumptions, stats, limit, kernel, true, policy, fused);
    return search<1>(graph, assumptions, stats, limit, kernel, true, policy, fused);
}
}  // namespace circuit
