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

std::uint8_t lift_rows(const Cut& branch, const Cut& merged) {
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

constexpr auto truth_expansions = [] {
    std::array<std::array<std::uint8_t, 256>, 8> expansions{};
    for (unsigned subset = 0; subset < expansions.size(); ++subset) {
        for (unsigned row = 0; row < 8; ++row) {
            unsigned local = 0, position = 0;
            for (unsigned pin = 0; pin < 3; ++pin) {
                if (subset & (1U << pin)) local |= ((row >> pin) & 1U) << position++;
            }
            for (unsigned truth = 0; truth < 256; ++truth) {
                expansions[subset][truth] |= static_cast<std::uint8_t>(((truth >> local) & 1U) << row);
            }
        }
    }
    return expansions;
}();

std::uint8_t lift_lookup(const Cut& branch, const Cut& merged) {
    if (branch.leaves == merged.leaves || !branch.size) return branch.truth;
    unsigned subset = 0, source = 0;
    for (unsigned pin = 0; pin < merged.size && source < branch.size; ++pin) {
        if (merged.leaves[pin] == branch.leaves[source]) {
            subset |= 1U << pin;
            ++source;
        }
    }
    return truth_expansions[subset][branch.truth];
}

template<typename Operation>
auto sample_cut_operation(bool profile, std::size_t& calls, std::uint64_t& nanoseconds, Operation operation) {
    if (!profile || (++calls % 64) != 0) return operation();
    const auto start = std::chrono::steady_clock::now();
    const auto result = operation();
    nanoseconds += std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now() - start).count();
    return result;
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

struct SelectCircuit {
    unsigned control = 3;
    unsigned signs = 0;
};

std::array<SelectCircuit, 256> select_tables() {
    std::array<SelectCircuit, 256> table{};
    for (unsigned control = 0; control < 3; ++control) {
        for (unsigned sign = 0; sign < 8; ++sign) {
            const auto a = columns[control] ^ ((sign & 1U) ? 0xffU : 0);
            const auto b = columns[(control + 1) % 3] ^ ((sign & 2U) ? 0xffU : 0);
            const auto c = columns[(control + 2) % 3] ^ ((sign & 4U) ? 0xffU : 0);
            table[evaluate_gate(Op::select, a, b, c)] = {control, sign};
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

template<typename Candidate>
void enumerate_cuts(const Gate& gate, const std::vector<Cuts>& cuts, Cuts& saved,
                    const PackedPolicy& policy, PackedStats& stats, Candidate candidate) {
    const auto arity = num_args(gate.op);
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
                    const auto truth = sample_cut_operation(policy.profile_cuts, stats.aig_lift_calls,
                        stats.aig_lift_sample_ns, [&] {
                            return policy.cut_planner == PackedCutPlanner::rows ? lift_rows(*branches[p], merged)
                                                                                : lift_lookup(*branches[p], merged);
                        });
                    masks[p] = truth ^ ((gate.args[p] & 1) ? 0xff : 0);
                }
                merged.truth = static_cast<std::uint8_t>(evaluate_gate(gate.op, masks[0], masks[1], masks[2]));
                saved.retain(merged);
                if (merged.size == 3) candidate(merged);
            }
        }
    }
}

AigReplacement best_replacement(const Graph& graph, Signal node, const Gate& gate, const std::vector<Cuts>& cuts,
                                Cuts& saved, std::span<const unsigned> fanout, PackedFusion fusion,
                                const PackedPolicy& policy, PackedStats& stats) {
    static const auto majority = majority_signs();
    static const auto selects = select_tables();
    AigReplacement best;
    unsigned best_savings = 0;
    std::array<std::array<Signal, 3>, cuts_per_node * cuts_per_node * cuts_per_node> counted;
    auto counted_end = counted.begin();
    enumerate_cuts(gate, cuts, saved, policy, stats, [&](const Cut& merged) {
        const auto maj = majority[merged.truth];
        const bool parity = merged.truth == 0x96 || merged.truth == 0x69;
        const bool select = selects[merged.truth].control < 3;
        if (maj < 0 && !parity && !select) return;
        if (std::find(counted.begin(), counted_end, merged.leaves) != counted_end) return;
        // The concatenated branch interiors can overcount shared gates.
        if (policy.cut_planner == PackedCutPlanner::bounded && merged.interior <= best_savings + 1) {
            ++stats.aig_cut_bound_skips;
            return;
        }
        const auto savings = sample_cut_operation(policy.profile_cuts, stats.aig_savings_calls,
            stats.aig_savings_sample_ns, [&] { return verified_savings(graph, node, merged, fanout); });
        if (!savings) return;
        *counted_end++ = merged.leaves;
        stats.aig_majority_cuts += maj >= 0;
        stats.aig_parity_cuts += parity;
        stats.aig_select_cuts += select;
        if (savings <= best_savings) return;
        const bool choose_majority = maj >= 0 && fusion != PackedFusion::parity3;
        const bool choose_parity = parity && fusion != PackedFusion::majority;
        if (!choose_majority && !choose_parity) return;
        const auto signs = choose_majority ? static_cast<unsigned>(maj) : unsigned(merged.truth == 0x69);
        best_savings = savings;
        best.operation = choose_majority ? PackedFusion::majority : PackedFusion::parity3;
        for (unsigned i = 0; i < 3; ++i) best.pins[i] = 2 * merged.leaves[i] + ((signs >> i) & 1U);
    });
    return best;
}

std::span<const Signal> dependencies(const Graph& graph, const AigCover& cover, Signal node) {
    if (cover.replacements[node].operation != PackedFusion::off) return cover.replacements[node].pins;
    const auto& gate = graph.nodes[node];
    return {gate.args.data(), num_args(gate.op)};
}

struct AdditionalSavings {
    std::size_t removed = 0, binary_pairs = 0, luts = 0;
};

AdditionalSavings count_additional(const Graph& graph, AigCover& cover,
                                  std::span<const std::vector<Cut>> candidates,
                                  std::vector<unsigned> fanout, bool select_only, bool apply) {
    static const auto selects = select_tables();
    const auto first_gate = graph.inputs + 1;
    AdditionalSavings total;
    for (std::size_t node = graph.nodes.size(); node-- > first_gate;) {
        if (!fanout[node] || candidates[node].empty()) continue;
        unsigned best_savings = 0;
        const Cut* best = nullptr;
        for (const auto& cut : candidates[node]) {
            if (cut.interior <= best_savings + 1 || (select_only && selects[cut.truth].control == 3)) continue;
            const auto savings = verified_savings(graph, static_cast<Signal>(node), cut, fanout);
            if (savings > best_savings) {
                best_savings = savings;
                best = &cut;
            }
        }
        if (!best) continue;
        for (auto leaf : best->leaves) ++fanout[leaf];
        unsigned removed = 0, binary = 0;
        const auto release = [&](auto&& self, Signal current) -> void {
            if (--fanout[current] || current < first_gate) return;
            ++removed;
            binary += dependencies(graph, cover, current).size() == 2;
            for (const auto pin : dependencies(graph, cover, current)) self(self, pin / 2);
        };
        for (const auto pin : dependencies(graph, cover, static_cast<Signal>(node))) release(release, pin / 2);
        total.removed += removed;
        total.binary_pairs += removed == 1 && binary == 1 && num_args(graph.nodes[node].op) == 2;
        if (apply) {
            const auto [control, signs] = selects[best->truth];
            auto& replacement = cover.replacements[node];
            if (control < 3) {
                replacement.operation = PackedFusion::select;
                for (unsigned i = 0; i < 3; ++i) {
                    replacement.pins[i] = 2 * best->leaves[(control + i) % 3] + ((signs >> i) & 1U);
                }
            } else {
                replacement.operation = PackedFusion::lut3;
                replacement.truth = best->truth;
                for (unsigned i = 0; i < 3; ++i) replacement.pins[i] = 2 * best->leaves[i];
                ++total.luts;
            }
        }
    }
    if (apply) {
        for (std::size_t node = 0; node < fanout.size(); ++node) cover.live[node] = fanout[node] != 0;
    }
    return total;
}

void additional_cuts(const Graph& graph, AigCover& cover, const PackedPolicy& policy, PackedStats& stats) {
    const auto count = graph.nodes.size();
    const auto first_gate = graph.inputs + 1;
    std::vector<unsigned> fanout(count);
    ++fanout[graph.outputs.front() / 2];
    for (std::size_t node = count; node-- > first_gate;) {
        if (!fanout[node]) continue;
        for (const auto pin : dependencies(graph, cover, static_cast<Signal>(node))) ++fanout[pin / 2];
    }

    // Protected MAJ/XOR3 operations are leaves in this second pass.
    std::vector<Cuts> cuts(count);
    std::vector<std::vector<Cut>> candidates(count);
    for (Signal node = 1; node < count; ++node) {
        if (!fanout[node]) continue;
        auto& saved = cuts[node];
        saved.entries[0] = Cut{{node, 0, 0}, 1, 0, columns[0]};
        if (node < first_gate || cover.replacements[node].operation != PackedFusion::off) continue;
        enumerate_cuts(graph.nodes[node], cuts, saved, policy, stats, [&](const Cut& cut) {
            if (cut.interior >= 2) candidates[node].push_back(cut);
        });
    }
    const bool apply_select = policy.aig_luts == AigLutMode::select;
    const bool apply_generic = policy.aig_luts == AigLutMode::ternary;
    AdditionalSavings generic, select;
    if (apply_generic) {
        select = count_additional(graph, cover, candidates, fanout, true, false);
        generic = count_additional(graph, cover, candidates, std::move(fanout), false, true);
        stats.aig_removed_gates += generic.removed;
        stats.aig_luts_applied = generic.luts;
    } else {
        generic = count_additional(graph, cover, candidates, fanout, false, false);
        select = count_additional(graph, cover, candidates, std::move(fanout), true, apply_select);
        if (apply_select) stats.aig_removed_gates += select.removed;
    }
    stats.aig_extra_lut_removed = generic.removed;
    stats.aig_extra_lut_pairs = generic.binary_pairs;
    stats.aig_extra_select_removed = select.removed;
}

}  // namespace

AigCover cover_aig(const Graph& graph, PackedFusion fusion, const PackedPolicy& policy, PackedStats& stats) {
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
        result.replacements[node] = best_replacement(graph, node, graph.nodes[node], cuts, saved, fanout, fusion, policy, stats);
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
    if (policy.aig_luts != AigLutMode::off) additional_cuts(graph, result, policy, stats);
    return result;
}

}  // namespace circuit::packed_detail
