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

void emit_evex_memory(Bytes& code, std::uint8_t map, std::uint8_t operands, std::uint8_t opcode,
                       unsigned reg, Signal slot) {
    // EVEX full-vector memory operands use a scaled disp8 when the slot fits.
    const bool short_offset = slot <= 127;
    code.insert(code.end(), {0x62, map, operands, 0x48, opcode,
                             static_cast<std::uint8_t>((short_offset ? 0x40 : 0x80) | (reg << 3) | 7)});
    if (short_offset) {
        code.push_back(static_cast<std::uint8_t>(slot));
    } else {
        const auto offset = static_cast<std::uint32_t>(slot * slot_bytes);
        for (unsigned shift = 0; shift < 32; shift += 8) {
            code.push_back(static_cast<std::uint8_t>(offset >> shift));
        }
    }
}

int forward_input(const Instruction& instruction, Signal slot) {
    const auto op = instruction.op;
    const unsigned arity = op == EvalOp::conjunction || op == EvalOp::parity ? 2 : 3;
    int result = -1;
    for (unsigned input = 0; input < arity; ++input) {
        if (instruction.args[input] / 2 != slot) continue;
        if (result != -1 || (op == EvalOp::select && input != 0)) return -1;
        result = static_cast<int>(input);
    }
    return result;
}

void emit_avx512(Bytes& code, const Instruction& instruction, int forward, bool keep_in_register) {
    // VPTERNLOGQ uses the old destination, a register, and a memory operand.
    // Two-input gates use the memory operand for their second input.
    constexpr auto truth = [] {
        std::array<std::array<std::uint8_t, 8>, 5> table{};
        for (unsigned op = 0; op < table.size(); ++op) {
            for (unsigned sign = 0; sign < table[op].size(); ++sign) {
                for (unsigned index = 0; index < 8; ++index) {
                    const bool a = bool(index & 4) != bool(sign & 1);
                    const bool b = bool(index & (op < 2 ? 1 : 2)) != bool(sign & 2);
                    const bool c = bool(index & 1) != bool(sign & 4);
                    bool bit;
                    switch (static_cast<EvalOp>(op + 1)) {
                    case EvalOp::conjunction: bit = a && b; break;
                    case EvalOp::parity: bit = a != b; break;
                    case EvalOp::select: bit = a ? b : c; break;
                    case EvalOp::majority: bit = (a && b) || ((a || b) && c); break;
                    case EvalOp::parity3: bit = (a != b) != c; break;
                    }
                    table[op][sign] |= static_cast<std::uint8_t>(unsigned(bit) << index);
                }
            }
        }
        return table;
    }();
    const auto op = static_cast<unsigned>(instruction.op) - 1;
    auto pins = instruction.args;
    if (forward > 0) std::swap(pins[0], pins[forward]);
    const auto [a, b, c] = pins;
    const auto sign = (a & 1) | ((b & 1) << 1) | ((c & 1) << 2);
    if (forward == -1) emit_evex_memory(code, 0xf1, 0xfe, 0x6f, 0, a / 2);  // VMOVDQU64.
    if (op >= 2) emit_evex_memory(code, 0xf1, 0xfe, 0x6f, 1, b / 2);
    emit_evex_memory(code, 0xf3, op < 2 ? 0xfd : 0xf5, 0x25, 0, (op < 2 ? b : c) / 2);  // VPTERNLOGQ.
    code.push_back(truth[op][sign]);
    if (!keep_in_register) emit_evex_memory(code, 0xf1, 0xfe, 0x7f, 0, instruction.output);
}

}  // namespace

// Each generated function takes the scratch base in RDI under the System V ABI.
GeneratedCode::~GeneratedCode() {
    if (code_) munmap(code_, bytes_);
}

std::size_t GeneratedCode::build(std::span<const Instruction> instructions, PackedCodegen mode,
                                 bool forward, PackedStats& stats) {
    constexpr std::size_t limit = 8 * 1024 * 1024;
    // Both backends emit at most 64 bytes per gate.
    constexpr std::size_t bytes_per_gate_bound = 64;
    if (instructions.empty() || instructions.size() > limit / bytes_per_gate_bound) return 0;
    full_width_ = mode == PackedCodegen::avx512;
    const auto chunk = full_width_ ? instructions.size() : std::size_t{256};
    std::vector<std::uint8_t> machine;
    std::vector<std::size_t> entries;
    std::size_t forwarded_loads = 0, forwarded_stores = 0;
    machine.reserve(bytes_per_gate_bound * instructions.size());
    for (std::size_t i = 0; i < instructions.size(); i += chunk) {
        entries.push_back(machine.size());
        machine.insert(machine.end(), {0xf3, 0x0f, 0x1e, 0xfa});  // ENDBR64 for indirect entry.
        if (!full_width_) emit_vex_register(machine, 0x76, 7, 7, 7);  // VPCMPEQD creates the inversion mask.
        const auto block = instructions.subspan(i, std::min(chunk, instructions.size() - i));
        int previous = -1;
        for (std::size_t instruction_index = 0; instruction_index < block.size(); ++instruction_index) {
            const auto& instruction = block[instruction_index];
            if (!full_width_) {
                emit_avx2(machine, instruction);
                continue;
            }
            const int next = forward && instruction_index + 1 < block.size()
                ? forward_input(block[instruction_index + 1], instruction.output) : -1;
            // The next operation consumes the register before writing its own result.
            // Elide the store only when no later operation or tile needs the slot.
            const bool keep_in_register = instruction.dies_at_next_instruction && next != -1;
            emit_avx512(machine, instruction, previous, keep_in_register);
            forwarded_loads += previous != -1;
            forwarded_stores += keep_in_register;
            previous = next;
        }
        machine.insert(machine.end(), {0xc5, 0xf8, 0x77, 0xc3});  // VZEROUPPER, RET.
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
