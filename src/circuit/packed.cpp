#include "circuit/circuit.hpp"

#include <algorithm>
#include <bit>
#include <cstdlib>

namespace circuit {
namespace {
template<std::size_t words>
std::optional<std::vector<int>> search(const Graph& graph, std::span<const int> assumptions, std::size_t& batches) {
    // Each word simulates 64 consecutive assignments to the primary inputs.
    constexpr std::size_t gate_budget = 12'000'000;
    if ((graph.inputs > 17 && assumptions.empty()) || graph.nodes.size() > 100'000 || graph.outputs.size() != 1) {
        return std::nullopt;
    }
    constexpr std::array<std::uint64_t, 6> columns{
        0xaaaaaaaaaaaaaaaaULL, 0xccccccccccccccccULL, 0xf0f0f0f0f0f0f0f0ULL,
        0xff00ff00ff00ff00ULL, 0xffff0000ffff0000ULL, 0xffffffff00000000ULL};
    std::vector<int> model(graph.inputs, 0);
    for (const int literal : assumptions) {
        auto& fixed = model[std::abs(literal) - 1];  // query() validated the input index.
        if (fixed == -literal) return std::nullopt;
        fixed = literal;
    }
    std::vector<std::size_t> free;
    for (std::size_t i = 0; i < model.size(); ++i) {
        if (!model[i]) {
            free.push_back(i);
            if (free.size() > 17) return std::nullopt;
        }
    }
    const auto assignments = std::size_t{1} << free.size();
    const auto limit = std::min((assignments + 63) / 64, gate_budget / graph.nodes.size());
    using Block = std::array<std::uint64_t, words>;
    std::vector<Block> values(graph.nodes.size());
    for (std::size_t i = 0; i < model.size(); ++i) values[i + 1].fill(-std::uint64_t(model[i] > 0));
    for (std::size_t i = 0; i < std::min(free.size(), columns.size()); ++i) {
        values[free[i] + 1].fill(columns[i]);
    }
    for (std::size_t block = 0; block < limit; block += words) {
        const auto used = std::min(words, limit - block);
        batches += used;
        for (std::size_t i = columns.size(); i < free.size(); ++i) {
            for (std::size_t w = 0; w < words; ++w)
                values[free[i] + 1][w] = -std::uint64_t(((block + w) >> (i - columns.size())) & 1);
        }
        for (std::size_t i = graph.inputs + 1; i < graph.nodes.size(); ++i) {
            const auto& [op, args] = graph.nodes[i];
            const auto [a, b, c] = args;
            const auto& left = values[a / 2];
            const auto& right = values[b / 2];
            const auto& third = values[c / 2];
            const auto inverted = [](Signal pin) { return -std::uint64_t(pin & 1); };
            for (std::size_t w = 0; w < words; ++w)
                values[i][w] = evaluate_gate(op, left[w] ^ inverted(a), right[w] ^ inverted(b), third[w] ^ inverted(c));
        }
        const Signal root = graph.outputs.front();
        for (std::size_t w = 0; w < used; ++w) {
            const auto hits = values[root / 2][w] ^ -std::uint64_t(root & 1);
            if (!hits) continue;
            const auto assignment = 64 * (block + w) + std::countr_zero(hits);
            for (std::size_t i = 0; i < free.size(); ++i) {
                const int variable = static_cast<int>(free[i] + 1);
                model[free[i]] = (assignment >> i) & 1 ? variable : -variable;
            }
            return model;
        }
    }
    return std::nullopt;
}
}  // namespace

std::optional<std::vector<int>> packed_witness(const Graph& graph, std::span<const int> assumptions,
                                                std::size_t& batches, bool wide) {
    if (wide && graph.inputs >= 9) return search<8>(graph, assumptions, batches);
    return search<1>(graph, assumptions, batches);
}
}  // namespace circuit
