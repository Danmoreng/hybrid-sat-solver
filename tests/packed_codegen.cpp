#include "circuit/packed_codegen.hpp"

#include <cstdlib>
#include <iostream>

#ifdef CIRCUIT_PACKED_CODEGEN
namespace {
using circuit::PackedCodegen;
using circuit::PackedPolicy;
using circuit::PackedStats;
using circuit::Signal;
using circuit::packed_detail::EvalOp;
using circuit::packed_detail::GeneratedCode;
using circuit::packed_detail::Instruction;

using Scratch = std::vector<std::array<std::uint64_t, 8>>;

void check(bool passed, const char* message) {
    if (passed) return;
    std::cerr << message << '\n';
    std::exit(EXIT_FAILURE);
}

void interpret(std::span<const Instruction> instructions, Scratch& scratch) {
    for (const auto& instruction : instructions) {
        for (unsigned word = 0; word < 8; ++word) {
            const auto value = [&](Signal literal) {
                return scratch[literal / 2][word] ^ -std::uint64_t(literal & 1);
            };
            const auto a = value(instruction.args[0]), b = value(instruction.args[1]), c = value(instruction.args[2]);
            auto& out = scratch[instruction.output][word];
            switch (instruction.op) {
            case EvalOp::conjunction: out = a & b; break;
            case EvalOp::parity: out = a ^ b; break;
            case EvalOp::select: out = (a & b) | (~a & c); break;
            case EvalOp::majority: out = (a & b) | (b & c) | (a & c); break;
            case EvalOp::parity3: out = a ^ b ^ c; break;
            case EvalOp::lut3: {
                std::uint64_t result = 0;
                for (unsigned bit = 0; bit < 64; ++bit) {
                    const unsigned row = ((a >> bit) & 1) | (((b >> bit) & 1) << 1) | (((c >> bit) & 1) << 2);
                    result |= std::uint64_t((instruction.truth >> row) & 1) << bit;
                }
                out = result;
                break;
            }
            }
        }
    }
}

PackedStats verify(std::span<const Instruction> instructions, Signal root, std::size_t resident_limit, std::size_t bases = 0) {
    constexpr unsigned slots = 2500;
    PackedPolicy policy;
    policy.codegen_forward = true;
    policy.codegen_residents = resident_limit;
    policy.codegen_bases = bases;
    PackedStats stats;
    stats.scratch_slots = slots;
    GeneratedCode machine;
    check(machine.build(instructions, root, PackedCodegen::avx512, policy, stats) != 0, "could not generate code");
    std::uint64_t state = 17;
    for (int repeat = 0; repeat < 3; ++repeat) {
        Scratch actual(slots);
        for (auto& slot : actual) {
            for (auto& word : slot) {
                state ^= state << 13;
                state ^= state >> 7;
                state ^= state << 17;
                word = state;
            }
        }
        actual[0].fill(0);
        actual[1].fill(0xaaaaaaaaaaaaaaaaULL);
        actual[2].fill(0xccccccccccccccccULL);
        actual[3].fill(0xf0f0f0f0f0f0f0f0ULL);
        auto reference = actual;
        interpret(instructions, reference);
        machine.evaluate(actual.front().data());
        check(actual[root] == reference[root], "AVX-512 result differs from scalar interpretation");
    }
    return stats;
}

void repeated_select() {
    for (unsigned signs = 0; signs < 8; ++signs) {
        for (bool aliased : {false, true}) {
            for (unsigned data_pin : {1U, 2U}) {
                std::array args{4U, 6U, 8U};
                args[data_pin] = 300;
                if (aliased) args[3 - data_pin] = 300;
                for (unsigned pin = 0; pin < 3; ++pin) args[pin] |= (signs >> pin) & 1;
                const std::array instructions{
                    Instruction{EvalOp::parity, 150, {2, 4, 0}, true},
                    Instruction{EvalOp::select, 150, args},
                };
                for (unsigned residents : {1U, 2U}) {
                    const auto stats = verify(instructions, 150, residents);
                    check(stats.forward_loads > 0 && stats.forward_stores == 1, "expected forwarding and a skipped store");
                }
            }
        }
    }
}

void register_boundaries() {
    constexpr std::array operations{EvalOp::conjunction, EvalOp::parity, EvalOp::select, EvalOp::majority, EvalOp::parity3};
    constexpr std::array<Signal, 10> boundaries{126, 127, 128, 254, 255, 256, 511, 512, 2047, 2048};
    std::array<Signal, 32> results{};
    std::vector<Instruction> instructions;
    for (unsigned i = 0; i < results.size(); ++i) {
        results[i] = i < boundaries.size() ? boundaries[i] : 2400 + i;
        instructions.push_back({operations[i % operations.size()], results[i],
                                {2 * (i + 1) + (i & 1), 2 * (i + 33) + ((i >> 1) & 1),
                                 2 * (i + 65) + ((i >> 2) & 1)}});
    }
    const auto root = results.back();
    for (unsigned i = static_cast<unsigned>(results.size()) - 1; i-- > 0;) {
        // Reuse the root slot immediately, while other cached results still have a consumer.
        instructions.push_back({operations[i % operations.size()], root, {2 * results[i], 2 * root + 1, 3}});
    }
    for (unsigned residents : {0U, 1U, 2U, 4U, 8U, 16U, 24U, 28U}) {
        const auto stats = verify(instructions, root, residents).avx512_codegen;
        const auto short_stats = verify(instructions, root, residents, 8).avx512_codegen;
        check(short_stats.bases > 0 && short_stats.disp8 > stats.disp8 && short_stats.disp32 < stats.disp32,
              "expected centered addresses above slot 2048");
        if (residents >= 2) {
            check(stats.peak_residents == residents, "test did not reach the requested registers");
            check(stats.spills > 0 && stats.final_stores == 1, "test did not exercise spilling and root materialization");
        }
    }
}
void generic_luts() {
    for (unsigned truth = 0; truth < 256; ++truth) {
        for (unsigned pin = 0; pin < 3; ++pin) {
            std::array args{2U, 4U, 6U};
            const auto input = args[pin];
            args[pin] = 300;
            for (unsigned i = 0; i < 3; ++i) args[i] |= (truth >> i) & 1;
            const std::array instructions{
                Instruction{EvalOp::conjunction, 150, {input, 1, 0}, true},
                Instruction{EvalOp::lut3, 150, args, false, static_cast<std::uint8_t>(truth)},
            };
            verify(instructions, 150, pin == 0 ? 0 : 1);
            verify(instructions, 150, 2);
        }
        const std::array alias{
            Instruction{EvalOp::lut3, 128, {2, 3, 1}, false, static_cast<std::uint8_t>(truth)},
        };
        verify(alias, 128, 8);
    }
}

void address_boundaries() {
    std::vector<Instruction> instructions;
    constexpr Signal root = 75;
    for (Signal cluster = 0; cluster < 8; ++cluster) {
        const auto left = 128 + 300 * cluster;
        const auto right = left + 255;
        instructions.push_back({EvalOp::majority, root, {2 * root, 2 * left, 2 * right}});
        instructions.push_back({EvalOp::select, root, {2 * root, 2 * left + 1, 2 * right}});
    }
    const auto legacy = verify(instructions, root, 0).avx512_codegen;
    const auto centered = verify(instructions, root, 0, 8).avx512_codegen;
    check(centered.bases == 8 && centered.disp32 == 0 && centered.disp8 == legacy.disp8 + legacy.disp32,
          "expected eight centered bases covering both signed endpoints");
}

}  // namespace
#endif

int main() {
#ifdef CIRCUIT_PACKED_CODEGEN
    if (__builtin_cpu_supports("avx512f")) {
        repeated_select();
        register_boundaries();
        address_boundaries();
        generic_luts();
    }
#endif
}
