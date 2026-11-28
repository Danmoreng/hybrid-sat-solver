#pragma once

#include "circuit/circuit.hpp"

namespace circuit::packed_detail {

// Keep plan-only operations separate from the graph used for semantics and proofs.
enum class EvalOp {
    conjunction = static_cast<int>(Op::conjunction),
    parity = static_cast<int>(Op::parity),
    select = static_cast<int>(Op::select),
    majority, parity3, lut3,
};

struct Instruction {
    EvalOp op;
    Signal output;
    std::array<Signal, 3> args;
    bool dies_at_next_instruction = false;
    // Generic LUT rows use the first plan pin as the least significant bit.
    std::uint8_t truth = 0;
};

#if defined(__linux__) && defined(__x86_64__) && (defined(__GNUC__) || defined(__clang__))
#define CIRCUIT_PACKED_CODEGEN 1

class GeneratedCode {
public:
    GeneratedCode() = default;
    GeneratedCode(const GeneratedCode&) = delete;
    GeneratedCode& operator=(const GeneratedCode&) = delete;
    ~GeneratedCode();

    std::size_t build(std::span<const Instruction> instructions, Signal root_slot, PackedCodegen mode,
                      const PackedPolicy& policy, PackedStats& stats);
    void evaluate(std::uint64_t* scratch) const;

private:
    bool full_width_ = false;
    std::uint8_t* code_ = nullptr;
    std::size_t bytes_ = 0;
    std::vector<std::size_t> entries_;
};
#endif

}  // namespace circuit::packed_detail
