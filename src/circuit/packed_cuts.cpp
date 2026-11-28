#include "circuit/packed_cuts.hpp"

#include <algorithm>
#include <functional>

namespace circuit::packed_detail {
namespace {

constexpr std::array<std::uint8_t, 3> columns{0xaa, 0xcc, 0xf0};
constexpr std::size_t max_interior = 8;
constexpr std::size_t cuts_per_node = 6;

struct Cut {
    std::array<Signal, 3> leaves{};
    unsigned size = 0;
    unsigned interior = 0;
    std::uint8_t truth = 0;
};

// Keep the trivial cut and a few nontrivial cuts per node. All merged cuts
// are considered for replacing the current node, even if they are not saved.
struct Cuts {
    std::array<Cut, cuts_per_node> entries{};
    unsigned used = 1;

    std::span<const Cut> choices() const { return {entries.data(), used}; }

    void retain(const Cut& cut) {
        if (used < entries.size()) {
            entries[used++] = cut;
        } else {
            auto worst = std::max_element(entries.begin() + 1, entries.end(),
                [](const Cut& a, const Cut& b) { return a.size < b.size; });
            if (cut.size < worst->size) *worst = cut;
        }
    }
};

bool insert_leaf(Cut& destination, Signal node) {
    auto first = destination.leaves.begin();
    auto end = first + destination.size;
    auto where = std::lower_bound(first, end, node);
    if (where != end && *where == node) return true;
    if (destination.size == destination.leaves.size()) return false;
    std::move_backward(where, end, end + 1);
    *where = node;
    ++destination.size;
    return true;
}

std::uint8_t lift_truth(const Cut& branch, const Cut& merged) {
    if (branch.leaves == merged.leaves || !branch.size) return branch.truth;
    std::array<unsigned, 3> position{};
    for (unsigned i = 0; i < branch.size; ++i) {
        position[i] = static_cast<unsigned>(std::ranges::find(merged.leaves, branch.leaves[i]) - merged.leaves.begin());
    }
    std::uint8_t mask = 0;
    for (unsigned assignment = 0; assignment < 8; ++assignment) {
        unsigned original = 0;
        for (unsigned i = 0; i < branch.size; ++i) original |= ((assignment >> position[i]) & 1U) << i;
        mask |= static_cast<std::uint8_t>(((branch.truth >> original) & 1U) << assignment);
    }
    return mask;
}

std::array<int, 256> majority_signs() {
    std::array<int, 256> table;
    table.fill(-1);
    for (unsigned sign = 0; sign < 8; ++sign) {
        const auto a = columns[0] ^ ((sign & 1U) ? 0xffU : 0);
        const auto b = columns[1] ^ ((sign & 2U) ? 0xffU : 0);
        const auto c = columns[2] ^ ((sign & 4U) ? 0xffU : 0);
        table[(a & b) | ((a | b) & c)] = static_cast<int>(sign);
    }
    return table;
}

std::array<bool, 256> select_tables() {
    std::array<bool, 256> table{};
    for (unsigned control = 0; control < 3; ++control) {
        for (unsigned sign = 0; sign < 8; ++sign) {
            const auto a = columns[control] ^ ((sign & 1U) ? 0xffU : 0);
            const auto b = columns[(control + 1) % 3] ^ ((sign & 2U) ? 0xffU : 0);
            const auto c = columns[(control + 2) % 3] ^ ((sign & 4U) ? 0xffU : 0);
            table[evaluate_gate(Op::select, a, b, c)] = true;
        }
    }
    return table;
}

unsigned verified_savings(const Graph& graph, Signal root, const Cut& cut, std::span<const unsigned> fanout) {
    std::array<Signal, max_interior> nodes{};
    unsigned used = 1;
    nodes[0] = root;
    for (unsigned i = 0; i < used; ++i) {
        const auto& gate = graph.nodes[nodes[i]];
        for (unsigned p = 0; p < num_args(gate.op); ++p) {
            const auto source = gate.args[p] / 2;
            const auto end = nodes.begin() + used;
            if (!source || std::ranges::find(cut.leaves, source) != cut.leaves.end() ||
                std::find(nodes.begin(), end, source) != end) continue;
            if (used == nodes.size()) return 0;
            nodes[used++] = source;
        }
    }
    // Unused entries are zero, so sorting all eight leaves them after the interior.
    std::ranges::sort(nodes, std::greater<>{});
    // A leaf in one operand's cut can occur inside another operand. Evaluate
    // again with the final cut boundary for all eight independent assignments.
    std::array<std::uint8_t, max_interior> truth{};
    for (unsigned i = used; i-- > 0;) {
        const auto& gate = graph.nodes[nodes[i]];
        std::array<std::uint8_t, 3> masks{};
        for (unsigned p = 0; p < num_args(gate.op); ++p) {
            const auto signal = gate.args[p];
            const auto node = signal / 2;
            std::uint8_t value = 0;
            if (node) {
                const auto leaf = std::ranges::find(cut.leaves, node);
                if (leaf != cut.leaves.end()) {
                    value = columns[leaf - cut.leaves.begin()];
                } else {
                    const auto child = std::find(nodes.begin() + i + 1, nodes.begin() + used, node);
                    if (child == nodes.begin() + used) return 0;
                    value = truth[child - nodes.begin()];
                }
            }
            masks[p] = value ^ ((signal & 1) ? 0xff : 0);
        }
        truth[i] = static_cast<std::uint8_t>(evaluate_gate(gate.op, masks[0], masks[1], masks[2]));
    }
    if (truth[0] != cut.truth) return 0;

    std::array<unsigned, max_interior> removed_uses{};
    unsigned savings = 0;
    for (unsigned i = 0; i < used; ++i) {
        const auto node = nodes[i];
        if (node != root) {
            if (removed_uses[i] != fanout[node]) continue;
            ++savings;
        }
        const auto& gate = graph.nodes[node];
        for (unsigned p = 0; p < num_args(gate.op); ++p) {
            const auto sibling = std::find(nodes.begin() + i + 1, nodes.begin() + used, gate.args[p] / 2);
            if (sibling != nodes.begin() + used) ++removed_uses[sibling - nodes.begin()];
        }
    }
    return savings;
}

AigReplacement best_replacement(const Graph& graph, Signal node, const Gate& gate, const std::vector<Cuts>& cuts,
                                Cuts& saved, std::span<const unsigned> fanout, PackedFusion fusion, PackedStats& stats) {
    static const auto majority = majority_signs();
    static const auto selects = select_tables();
    const auto arity = num_args(gate.op);
    AigReplacement best;
    unsigned best_savings = 0;
    std::array<std::array<Signal, 3>, cuts_per_node * cuts_per_node * cuts_per_node> counted;
    auto counted_end = counted.begin();
    for (const auto& a : cuts[gate.args[0] / 2].choices()) {
        for (const auto& b : cuts[gate.args[1] / 2].choices()) {
            for (const auto& c : cuts[gate.args[2] / 2].choices()) {
                const std::array branches{&a, &b, &c};
                Cut merged;
                merged.interior = 1 + a.interior + b.interior + c.interior;
                if (merged.interior > max_interior) continue;
                bool fits = true;
                for (unsigned p = 0; p < arity && fits; ++p) {
                    for (unsigned i = 0; i < branches[p]->size && fits; ++i) {
                        fits = insert_leaf(merged, branches[p]->leaves[i]);
                    }
                }
                if (!fits) continue;
                if (std::ranges::any_of(saved.choices(), [&](const Cut& old) { return old.leaves == merged.leaves; })) {
                    continue;
                }
                std::array<std::uint8_t, 3> masks{};
                for (unsigned p = 0; p < arity; ++p) {
                    masks[p] = lift_truth(*branches[p], merged) ^ ((gate.args[p] & 1) ? 0xff : 0);
                }
                merged.truth = static_cast<std::uint8_t>(evaluate_gate(gate.op, masks[0], masks[1], masks[2]));
                saved.retain(merged);
                if (merged.size != 3) continue;

                const auto maj = majority[merged.truth];
                const bool parity = merged.truth == 0x96 || merged.truth == 0x69;
                const bool select = selects[merged.truth];
                if (maj < 0 && !parity && !select) continue;
                if (std::find(counted.begin(), counted_end, merged.leaves) != counted_end) continue;
                const auto savings = verified_savings(graph, node, merged, fanout);
                if (!savings) continue;
                *counted_end++ = merged.leaves;
                stats.aig_majority_cuts += maj >= 0;
                stats.aig_parity_cuts += parity;
                stats.aig_select_cuts += select;
                if (savings <= best_savings) continue;
                const bool choose_majority = maj >= 0 && fusion != PackedFusion::parity3;
                const bool choose_parity = parity && fusion != PackedFusion::majority;
                if (!choose_majority && !choose_parity) continue;
                const auto signs = choose_majority ? static_cast<unsigned>(maj) : unsigned(merged.truth == 0x69);
                best_savings = savings;
                best.operation = choose_majority ? PackedFusion::majority : PackedFusion::parity3;
                for (unsigned i = 0; i < 3; ++i) best.pins[i] = 2 * merged.leaves[i] + ((signs >> i) & 1U);
            }
        }
    }
    return best;
}

}  // namespace

AigCover cover_aig(const Graph& graph, PackedFusion fusion, PackedStats& stats) {
    const auto count = graph.nodes.size();
    const auto first_gate = graph.inputs + 1;
    const auto root = graph.outputs.front() / 2;
    std::vector<unsigned> fanout(count);
    fanout[root] = 1;
    std::size_t original = 0;
    for (std::size_t node = count; node-- > first_gate;) {
        if (!fanout[node]) continue;
        ++original;
        const auto& gate = graph.nodes[node];
        for (unsigned p = 0; p < num_args(gate.op); ++p) ++fanout[gate.args[p] / 2];
    }
    AigCover result{std::vector<AigReplacement>(count), std::vector<bool>(count)};
    std::vector<Cuts> cuts(count);  // The empty cut of node zero represents constant false.
    for (Signal node = 1; node < count; ++node) {
        if (!fanout[node]) continue;
        auto& saved = cuts[node];
        saved.entries[0] = Cut{{node, 0, 0}, 1, 0, columns[0]};
        if (node < first_gate) continue;
        result.replacements[node] = best_replacement(graph, node, graph.nodes[node], cuts, saved, fanout, fusion, stats);
    }
    result.live[root] = true;
    std::size_t remaining = 0;
    for (std::size_t node = count; node-- > first_gate;) {
        if (!result.live[node]) continue;
        ++remaining;
        const auto& replacement = result.replacements[node];
        if (replacement.operation != PackedFusion::off) {
            stats.fused_majority += replacement.operation == PackedFusion::majority;
            stats.fused_parity3 += replacement.operation == PackedFusion::parity3;
            for (auto pin : replacement.pins) result.live[pin / 2] = true;
        } else {
            const auto& gate = graph.nodes[node];
            for (unsigned p = 0; p < num_args(gate.op); ++p) result.live[gate.args[p] / 2] = true;
        }
    }
    stats.aig_removed_gates = original - remaining;
    return result;
}

}  // namespace circuit::packed_detail
