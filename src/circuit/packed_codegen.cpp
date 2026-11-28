#include "circuit/packed_codegen.hpp"

#ifdef CIRCUIT_PACKED_CODEGEN
#include <algorithm>
#include <cstring>
#include <sys/mman.h>

namespace circuit::packed_detail {
namespace {
constexpr std::size_t slot_bytes = sizeof(std::array<std::uint64_t, 8>);

using Bytes = std::vector<std::uint8_t>;

void emit_vex_register(Bytes& code, std::uint8_t opcode, unsigned out, unsigned lhs, unsigned rhs) {
    // Low YMM registers, two-byte VEX, 256 bits, 66 prefix, register ModRM.
    code.insert(code.end(), {0xc5, static_cast<std::uint8_t>(0x85 | ((15 ^ lhs) << 3)), opcode,
                             static_cast<std::uint8_t>(0xc0 | (out << 3) | rhs)});
}

void emit_vex_memory(Bytes& code, std::uint8_t opcode, unsigned reg, Signal slot, std::uint8_t vex = 0xfe) {
    const auto offset = static_cast<std::uint32_t>(slot * slot_bytes);
    // Low registers, with base RDI and a signed 32-bit displacement.
    code.insert(code.end(), {0xc5, vex, opcode, static_cast<std::uint8_t>(0x87 | (reg << 3))});
    for (unsigned shift = 0; shift < 32; shift += 8) {
        code.push_back(static_cast<std::uint8_t>(offset >> shift));
    }
}

void emit_avx2(Bytes& code, const Instruction& instruction) {
    constexpr std::uint8_t vand = 0xdb, vandnot = 0xdf, vor = 0xeb, vxor = 0xef;
    const auto op = instruction.op;
    if (op == EvalOp::parity || op == EvalOp::parity3) {
        const auto [a, b, c] = instruction.args;
        emit_vex_memory(code, 0x6f, 0, a / 2);
        emit_vex_memory(code, vxor, 0, b / 2, 0xfd);  // VPXOR with YMM0 and a memory operand.
        if (op == EvalOp::parity3) emit_vex_memory(code, vxor, 0, c / 2, 0xfd);
        if ((a ^ b ^ (op == EvalOp::parity3 ? c : 0)) & 1) emit_vex_register(code, vxor, 0, 0, 7);
        emit_vex_memory(code, 0x7f, 0, instruction.output);
        return;
    }
    if (op == EvalOp::conjunction) {
        auto [a, b, unused] = instruction.args;
        if (b & 1) std::swap(a, b);
        const bool negate_both = (a & b & 1) != 0;
        emit_vex_memory(code, 0x6f, 0, a / 2);
        emit_vex_memory(code, negate_both ? vor : (a & 1) ? vandnot : vand, 0, b / 2, 0xfd);
        if (negate_both) emit_vex_register(code, vxor, 0, 0, 7);
        emit_vex_memory(code, 0x7f, 0, instruction.output);
        return;
    }
    for (unsigned pin = 0; pin < 3; ++pin) {
        const auto literal = instruction.args[pin];
        emit_vex_memory(code, 0x6f, pin, literal / 2);
        if (literal & 1) emit_vex_register(code, vxor, pin, pin, 7);
    }
    switch (op) {
    case EvalOp::conjunction:
    case EvalOp::parity:
    case EvalOp::parity3:
    case EvalOp::lut3:
        break;
    case EvalOp::select:
        emit_vex_register(code, vandnot, 3, 0, 2);
        emit_vex_register(code, vand, 0, 0, 1);
        emit_vex_register(code, vor, 0, 0, 3);
        break;
    case EvalOp::majority:
        emit_vex_register(code, vor, 3, 0, 1);
        emit_vex_register(code, vand, 0, 0, 1);
        emit_vex_register(code, vand, 3, 3, 2);
        emit_vex_register(code, vor, 0, 0, 3);
        break;
    }
    emit_vex_memory(code, 0x7f, 0, instruction.output);
}

constexpr unsigned arity(EvalOp op) {
    return op == EvalOp::conjunction || op == EvalOp::parity ? 2 : 3;
}

// The old destination, VVVV and R/M take bits 2, 1 and 0 of the VPTERNLOG index.
constexpr std::array pin_orders{
    std::array{0U, 1U, 2U}, std::array{0U, 2U, 1U},
    std::array{1U, 0U, 2U}, std::array{1U, 2U, 0U},
    std::array{2U, 1U, 0U}, std::array{2U, 0U, 1U},
};

constexpr bool evaluate(EvalOp op, bool a, bool b, bool c) {
    switch (op) {
    case EvalOp::conjunction: return a && b;
    case EvalOp::parity: return a != b;
    case EvalOp::select: return a ? b : c;
    case EvalOp::majority: return (a && b) || ((a || b) && c);
    case EvalOp::parity3: return (a != b) != c;
    case EvalOp::lut3: return false;
    }
    return false;
}

constexpr auto signed_truth = [] {
    std::array<std::array<std::array<std::uint8_t, 6>, 8>, 5> table{};
    for (unsigned operation = 0; operation < table.size(); ++operation) {
        const auto op = static_cast<EvalOp>(operation + 1);
        for (unsigned signs = 0; signs < table[operation].size(); ++signs) {
            for (unsigned order = 0; order < pin_orders.size(); ++order) {
                for (unsigned row = 0; row < 8; ++row) {
                    std::array<bool, 3> inputs{};
                    for (unsigned pin = 0; pin < arity(op); ++pin) {
                        const unsigned bit = arity(op) == 2 ? 2 * (1 - pin) : 2 - pin;
                        const unsigned input = pin_orders[order][pin];
                        inputs[input] = bool(row & (1U << bit)) != bool(signs & (1U << input));
                    }
                    if (evaluate(op, inputs[0], inputs[1], inputs[2])) {
                        table[operation][signs][order] |= static_cast<std::uint8_t>(1U << row);
                    }
                }
            }
        }
    }
    return table;
}();
static_assert([] {
    constexpr std::array unsigned_truth{0xa0U, 0x5aU, 0xcaU, 0xe8U, 0x96U};
    for (unsigned op = 0; op < unsigned_truth.size(); ++op) {
        for (unsigned orders = 0; orders < pin_orders.size(); ++orders) {
            if (op < 2 && orders != 0 && orders != 2) continue;
            const auto& pins = pin_orders[orders];
            for (unsigned signs = 0; signs < 8; ++signs) {
                for (unsigned row = 0; row < 8; ++row) {
                    const auto a = ((row >> 2) ^ (signs >> pins[0])) & 1;
                    const auto b = ((row >> 1) ^ (signs >> pins[1])) & 1;
                    const auto c = (row ^ (signs >> pins[op < 2 ? 1 : 2])) & 1;
                    const unsigned ordered = op < 2 ? (a << (2 * (1 - pins[0]))) | (c << (2 * (1 - pins[1])))
                                                    : (a << (2 - pins[0])) | (b << (2 - pins[1])) | (c << (2 - pins[2]));
                    if (((signed_truth[op][signs][orders] >> row) & 1) != ((unsigned_truth[op] >> ordered) & 1)) {
                        return false;
                    }
                }
            }
        }
    }
    return true;
}());
static_assert(signed_truth[static_cast<unsigned>(EvalOp::majority) - 1][1][0] == 0x8e);

std::uint8_t instruction_truth(const Instruction& instruction, unsigned order) {
    const auto& pins = instruction.args;
    const unsigned signs = (pins[0] & 1) | ((pins[1] & 1) << 1) | ((pins[2] & 1) << 2);
    if (instruction.op != EvalOp::lut3) {
        return signed_truth[static_cast<unsigned>(instruction.op) - 1][signs][order];
    }
    const auto& permutation = pin_orders[order];
    unsigned output = 0;
    for (unsigned row = 0; row < 8; ++row) {
        unsigned canonical = 0;
        for (unsigned pin = 0; pin < 3; ++pin) canonical |= ((row >> (2 - pin)) & 1U) << permutation[pin];
        output |= ((instruction.truth >> (canonical ^ signs)) & 1U) << row;
    }
    return static_cast<std::uint8_t>(output);
}

constexpr std::uint8_t evex_registers(std::uint8_t map, unsigned out, unsigned rm, bool memory) {
    return map ^ ((out & 8) ? 0x80 : 0) ^ ((out & 16) ? 0x10 : 0) ^
           ((rm & 8) ? 0x20 : 0) ^ ((!memory && (rm & 16)) ? 0x40 : 0);
}

void emit_disp32(Bytes& code, std::uint32_t displacement) {
    for (unsigned shift = 0; shift < 32; shift += 8) {
        code.push_back(static_cast<std::uint8_t>(displacement >> shift));
    }
}

struct LongReference {
    std::uint32_t offset;
    Signal slot;
};

class Avx512Emitter {
public:
    Avx512Emitter(Bytes& code, Avx512CodegenStats& stats, bool track_displacements)
        : code_(code), stats_(stats), track_displacements_(track_displacements) {}

    std::span<const LongReference> long_references() const { return long_references_; }

    void load(unsigned reg, Signal slot) {
        memory(0xf1, 0xfe, 0x48, 0x6f, reg, slot);
        ++stats_.loads;
    }

    void store(unsigned reg, Signal slot) {
        memory(0xf1, 0xfe, 0x48, 0x7f, reg, slot);
        ++stats_.stores;
    }

    void copy(unsigned out, unsigned source) {
        code_.insert(code_.end(), {0x62, evex_registers(0xf1, out, source, false), 0xfd, 0x48,
                                  0x6f, register_modrm(out, source)});
        ++stats_.copies;
    }

    void logic_memory(unsigned out, unsigned middle, Signal slot, std::uint8_t truth) {
        memory(0xf3, logic_p1(middle), logic_p2(middle), 0x25, out, slot);
        code_.push_back(truth);
        ++stats_.folded;
    }

    void logic_register(unsigned out, unsigned middle, unsigned last, std::uint8_t truth) {
        code_.insert(code_.end(), {0x62, evex_registers(0xf3, out, last, false), logic_p1(middle),
                                  logic_p2(middle), 0x25, register_modrm(out, last), truth});
    }

private:
    static constexpr std::uint8_t register_modrm(unsigned reg, unsigned rm) {
        return static_cast<std::uint8_t>(0xc0 | ((reg & 7) << 3) | (rm & 7));
    }

    static constexpr std::uint8_t logic_p1(unsigned middle) {
        return static_cast<std::uint8_t>(0x85 | ((15 ^ (middle & 15)) << 3));
    }

    static constexpr std::uint8_t logic_p2(unsigned middle) {
        return (middle & 16) ? 0x40 : 0x48;
    }

    void memory(std::uint8_t map, std::uint8_t p1, std::uint8_t p2, std::uint8_t opcode,
                unsigned reg, Signal slot) {
        // Full-vector memory operands use a 64-byte scaled disp8.
        const bool short_offset = slot <= 127;
        const auto position = code_.size();
        code_.insert(code_.end(), {0x62, evex_registers(map, reg, 7, true), p1, p2, opcode,
                                  static_cast<std::uint8_t>((short_offset ? 0x40 : 0x80) |
                                                            ((reg & 7) << 3) | 7)});
        if (short_offset) {
            code_.push_back(static_cast<std::uint8_t>(slot));
            ++stats_.disp8;
        } else {
            if (track_displacements_) long_references_.push_back({static_cast<std::uint32_t>(position), slot});
            emit_disp32(code_, static_cast<std::uint32_t>(slot * slot_bytes));
            ++stats_.disp32;
        }
    }

    Bytes& code_;
    Avx512CodegenStats& stats_;
    bool track_displacements_;
    std::vector<LongReference> long_references_;
};

std::vector<std::size_t> hot_centers(std::span<const LongReference> references, std::size_t slots, std::size_t limit) {
    constexpr std::size_t first_long = 128, span = 256;
    std::vector<std::size_t> counts(slots);
    for (const auto& reference : references) ++counts[reference.slot];
    std::vector<std::size_t> centers;
    while (centers.size() < limit) {
        const auto first_end = std::min(first_long + span, slots);
        std::size_t score = 0;
        for (auto slot = first_long; slot < first_end; ++slot) score += counts[slot];
        auto best_score = score;
        auto best_begin = first_long;
        for (auto end = first_end; end < slots; ++end) {
            score += counts[end];
            score -= counts[end - span];
            if (score > best_score) {
                best_score = score;
                best_begin = end + 1 - span;
            }
        }
        // Each changed displacement saves three bytes. A LEA costs seven.
        if (best_score < 3) break;
        const auto end = std::min(best_begin + span, slots);
        centers.push_back(std::min(best_begin + 128, end - 1));
        std::fill(counts.begin() + best_begin, counts.begin() + end, 0);
    }
    return centers;
}

void shorten_addresses(Bytes& code, std::span<const LongReference> references, std::size_t slots,
                       std::size_t limit, Avx512CodegenStats& stats) {
    constexpr std::size_t entry_size = 4;  // ENDBR64
    // Caller-saved System V registers except RDI, which keeps the original base.
    constexpr std::array base_registers{6U, 2U, 1U, 8U, 9U, 10U, 11U, 0U};
    if (references.empty()) return;
    const auto centers = hot_centers(references, slots, limit);
    if (centers.empty()) return;
    Bytes compact;
    compact.reserve(code.size());
    compact.insert(compact.end(), code.begin(), code.begin() + entry_size);
    for (std::size_t i = 0; i < centers.size(); ++i) {
        const unsigned base = base_registers[i];
        compact.insert(compact.end(), {static_cast<std::uint8_t>(base >= 8 ? 0x4c : 0x48), 0x8d,
                                       static_cast<std::uint8_t>(0x87 | ((base & 7) << 3))});
        emit_disp32(compact, static_cast<std::uint32_t>(centers[i] * slot_bytes));
    }
    auto copied_through = code.begin() + entry_size;
    for (const auto& reference : references) {
        for (std::size_t i = 0; i < centers.size(); ++i) {
            const int displacement = static_cast<int>(reference.slot) - static_cast<int>(centers[i]);
            if (displacement < -128 || displacement > 127) continue;
            const auto instruction = code.begin() + reference.offset;
            compact.insert(compact.end(), copied_through, instruction + 5);
            const auto base = base_registers[i];
            if (base >= 8) compact[compact.size() - 4] ^= 0x20;  // EVEX.B'
            compact.push_back(static_cast<std::uint8_t>(0x40 | (instruction[5] & 0x38) | (base & 7)));
            compact.push_back(static_cast<std::uint8_t>(displacement));
            copied_through = instruction + 10;
            ++stats.disp8;
            --stats.disp32;
            break;
        }
    }
    compact.insert(compact.end(), copied_through, code.end());
    code.swap(compact);
    stats.bases = centers.size();
}

int forward_input(const Instruction& instruction, Signal slot, bool permute) {
    const auto op = instruction.op;
    int result = -1;
    for (unsigned input = 0; input < arity(op); ++input) {
        if (instruction.args[input] / 2 != slot) continue;
        if (permute) return static_cast<int>(input);
        if (result != -1 || ((op == EvalOp::select || op == EvalOp::lut3) && input != 0)) return -1;
        result = static_cast<int>(input);
    }
    return result;
}

void emit_avx512(Avx512Emitter& emit, const Instruction& instruction, int forward, bool keep_in_register) {
    constexpr std::array orders_by_destination{0U, 2U, 4U};
    const auto order = forward < 0 ? 0U : orders_by_destination[forward];
    const auto& pins = pin_orders[order];
    const auto& args = instruction.args;
    const bool ternary = arity(instruction.op) == 3;
    const auto a = args[pins[0]] / 2;
    const auto b = args[pins[1]] / 2;
    const auto c = args[pins[ternary ? 2 : 1]] / 2;
    const auto truth = instruction_truth(instruction, order);
    if (forward < 0) emit.load(0, a);
    const bool alias_b = forward >= 0 && a == b;
    if (ternary && !alias_b) emit.load(1, b);
    const unsigned middle = ternary && !alias_b ? 1 : 0;
    if (forward >= 0 && a == c) emit.logic_register(0, middle, 0, truth);
    else emit.logic_memory(0, middle, c, truth);
    if (!keep_in_register) emit.store(0, instruction.output);
}

constexpr unsigned no_use = std::numeric_limits<unsigned>::max();
constexpr int no_register = -1;

struct UseAfter {
    unsigned output;
    std::array<unsigned, 3> input;
};

std::vector<UseAfter> find_next_uses(std::span<const Instruction> instructions, Signal root,
                                   std::size_t scratch_slots) {
    std::vector<unsigned> upcoming(scratch_slots, no_use);
    std::vector<UseAfter> uses(instructions.size());
    upcoming[root] = static_cast<unsigned>(instructions.size());
    for (unsigned position = static_cast<unsigned>(instructions.size()); position-- > 0;) {
        const auto& instruction = instructions[position];
        auto& usage = uses[position];
        usage.output = upcoming[instruction.output];
        // A recycled slot can be read by this instruction before it is overwritten.
        upcoming[instruction.output] = no_use;
        const auto pins = arity(instruction.op);
        for (unsigned pin = 0; pin < pins; ++pin) usage.input[pin] = upcoming[instruction.args[pin] / 2];
        for (unsigned pin = 0; pin < pins; ++pin) upcoming[instruction.args[pin] / 2] = position;
    }
    return uses;
}

class ResidentResults {
public:
    ResidentResults(Avx512Emitter& emit, Avx512CodegenStats& machine_stats, std::size_t& forwarded_loads,
                    std::size_t scratch_slots, std::size_t limit)
        : emit_(emit), machine_stats_(machine_stats), forwarded_loads_(forwarded_loads),
          slots_(scratch_slots, no_register), registers_(limit) {}

    void emit_instruction(const Instruction& instruction, const UseAfter& usage) {
        constexpr unsigned temp_destination = 30, temp_middle = 31;
        const auto pins = arity(instruction.op);
        const auto& args = instruction.args;
        const std::array slots{args[0] / 2, args[1] / 2, args[2] / 2};
        std::array<int, 3> sources{no_register, no_register, no_register};
        std::uint32_t pinned = 0;
        int target = no_register;
        unsigned first = 0;
        for (unsigned pin = 0; pin < pins; ++pin) {
            const int reg = slots_[slots[pin]];
            if (reg == no_register) continue;
            sources[pin] = reg;
            pinned |= std::uint32_t{1} << reg;
            registers_[reg].next_use = usage.input[pin];
            if (sources[first] == no_register) first = pin;
            if (target == no_register && usage.input[pin] == no_use) {
                target = reg;
                first = pin;
            }
        }

        if (target == no_register && usage.output != no_use) target = allocate(usage.output, pinned);
        const unsigned out = target == no_register ? temp_destination : static_cast<unsigned>(target);
        const auto input = sources[first];
        if (input == no_register) {
            emit_.load(out, slots[first]);
        } else {
            ++forwarded_loads_;
            if (out != static_cast<unsigned>(input)) emit_.copy(out, input);
        }

        // Leave a nonresident input for the folded operand, excluding aliases of the destination.
        unsigned order = first == 0 ? 0 : first == 1 ? 2 : 4;
        if (pins == 3) {
            const auto& normal = pin_orders[order];
            const auto b = normal[1], c = normal[2];
            if (sources[b] == no_register && slots[b] != slots[first] &&
                (sources[c] != no_register || slots[c] == slots[first])) ++order;
        }
        const auto& chosen = pin_orders[order];
        const auto last = chosen[pins - 1];
        const auto truth = instruction_truth(instruction, order);
        unsigned middle = out;
        if (pins == 3) {
            const auto pin = chosen[1];
            if (slots[pin] == slots[first]) {
                ++forwarded_loads_;
            } else if (sources[pin] != no_register) {
                middle = static_cast<unsigned>(sources[pin]);
                ++forwarded_loads_;
            } else {
                middle = temp_middle;
                emit_.load(middle, slots[pin]);
            }
        }
        if (slots[last] == slots[first]) {
            emit_.logic_register(out, middle, out, truth);
        } else if (sources[last] != no_register) {
            emit_.logic_register(out, middle, sources[last], truth);
        } else if (pins == 3 && slots[last] == slots[chosen[1]]) {
            emit_.logic_register(out, middle, middle, truth);
        } else {
            emit_.logic_memory(out, middle, slots[last], truth);
        }

        for (unsigned pin = 0; pin < pins; ++pin) {
            const int reg = sources[pin];
            if (reg != no_register && registers_[reg].next_use == no_use) release(reg);
        }
        if (usage.output == no_use) return;
        if (target == no_register) {
            emit_.store(out, instruction.output);
            return;
        }
        slots_[instruction.output] = target;
        registers_[target] = {.slot = instruction.output, .next_use = usage.output, .occupied = true};
        machine_stats_.peak_residents = std::max(machine_stats_.peak_residents, ++live_);
    }

    void finish(Signal root) {
        if (const int reg = slots_[root]; reg != no_register) {
            emit_.store(reg, root);
            ++machine_stats_.final_stores;
        }
    }

private:
    struct Register {
        Signal slot = 0;
        unsigned next_use = no_use;
        bool occupied = false;
    };

    int allocate(unsigned next_use, std::uint32_t pinned) {
        int victim = no_register;
        for (unsigned reg = 0; reg < registers_.size(); ++reg) {
            const auto& current = registers_[reg];
            if (!current.occupied) return static_cast<int>(reg);
            if ((pinned & (std::uint32_t{1} << reg)) || current.next_use < next_use) continue;
            victim = static_cast<int>(reg);
            next_use = current.next_use;
        }
        if (victim != no_register) {
            emit_.store(victim, registers_[victim].slot);
            ++machine_stats_.spills;
            release(victim);
        }
        return victim;
    }

    void release(int reg) {
        auto& current = registers_[reg];
        if (!current.occupied) return;
        slots_[current.slot] = no_register;
        current.occupied = false;
        --live_;
    }

    Avx512Emitter& emit_;
    Avx512CodegenStats& machine_stats_;
    std::size_t& forwarded_loads_;
    std::vector<int> slots_;
    std::vector<Register> registers_;
    std::size_t live_ = 0;
};

}  // namespace

// Each generated function takes the scratch base in RDI under the System V ABI.
GeneratedCode::~GeneratedCode() {
    if (code_) munmap(code_, bytes_);
}

std::size_t GeneratedCode::build(std::span<const Instruction> instructions, Signal root_slot,
                                 PackedCodegen mode,
                                 const PackedPolicy& policy, PackedStats& stats) {
    constexpr std::size_t limit = 8 * 1024 * 1024;
    // Both backends emit at most 64 bytes per gate.
    constexpr std::size_t bytes_per_gate_bound = 64;
    if (instructions.empty() || instructions.size() > limit / bytes_per_gate_bound) return 0;
    full_width_ = mode == PackedCodegen::avx512;
    const auto chunk = full_width_ ? instructions.size() : std::size_t{256};
    std::vector<std::uint8_t> machine;
    std::vector<std::size_t> entries;
    std::size_t forwarded_loads = 0, forwarded_stores = 0;
    Avx512CodegenStats avx512_stats;
    const auto base_limit = full_width_ ? policy.codegen_bases.value_or(0) : 0;
    Avx512Emitter emitter(machine, avx512_stats, base_limit != 0);
    const auto resident_limit = full_width_ ? policy.codegen_residents.value_or(0) : 0;
    machine.reserve(bytes_per_gate_bound * instructions.size());
    for (std::size_t i = 0; i < instructions.size(); i += chunk) {
        entries.push_back(machine.size());
        machine.insert(machine.end(), {0xf3, 0x0f, 0x1e, 0xfa});  // ENDBR64 for indirect entry.
        if (!full_width_) emit_vex_register(machine, 0x76, 7, 7, 7);  // VPCMPEQD creates the inversion mask.
        const auto block = instructions.subspan(i, std::min(chunk, instructions.size() - i));
        if (resident_limit >= 2) {
            const auto uses = find_next_uses(block, root_slot, stats.scratch_slots);
            ResidentResults results(emitter, avx512_stats, forwarded_loads, stats.scratch_slots, resident_limit);
            for (std::size_t position = 0; position < block.size(); ++position) {
                results.emit_instruction(block[position], uses[position]);
            }
            results.finish(root_slot);
            forwarded_stores = block.size() - avx512_stats.stores;
        }
        int previous = -1;
        for (std::size_t instruction_index = 0; resident_limit < 2 && instruction_index < block.size(); ++instruction_index) {
            const auto& instruction = block[instruction_index];
            if (!full_width_) {
                emit_avx2(machine, instruction);
                continue;
            }
            const int next = policy.codegen_forward && instruction_index + 1 < block.size()
                ? forward_input(block[instruction_index + 1], instruction.output, resident_limit == 1) : -1;
            // The next operation consumes the register before writing its own result.
            // Elide the store only when no later operation or tile needs the slot.
            const bool keep_in_register = instruction.dies_at_next_instruction && next != -1;
            emit_avx512(emitter, instruction, previous, keep_in_register);
            forwarded_loads += previous != -1;
            forwarded_stores += keep_in_register;
            previous = next;
        }
        machine.insert(machine.end(), {0xc5, 0xf8, 0x77, 0xc3});  // VZEROUPPER, RET.
    }
    if (base_limit != 0) {
        shorten_addresses(machine, emitter.long_references(), stats.scratch_slots, base_limit, avx512_stats);
    }
    if (machine.size() > limit) return 0;
    auto* allocation = mmap(nullptr, machine.size(), PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (allocation == MAP_FAILED) return 0;
    std::memcpy(allocation, machine.data(), machine.size());
    if (mprotect(allocation, machine.size(), PROT_READ | PROT_EXEC) != 0) {
        munmap(allocation, machine.size());
        return 0;
    }
    code_ = static_cast<std::uint8_t*>(allocation);
    bytes_ = machine.size();
    entries_ = std::move(entries);
    stats.forward_loads = forwarded_loads;
    stats.forward_stores = forwarded_stores;
    if (full_width_ && resident_limit < 2) avx512_stats.final_stores = 1;
    stats.avx512_codegen = avx512_stats;
    return bytes_;
}

void GeneratedCode::evaluate(std::uint64_t* scratch) const {
    using VectorFn = void (*)(std::uint64_t*);
    for (const auto entry : entries_) {
        const auto run = reinterpret_cast<VectorFn>(code_ + entry);
        run(scratch);
        if (!full_width_) run(scratch + 4);
    }
}

}  // namespace circuit::packed_detail
#endif
