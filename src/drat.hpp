#pragma once

#include <cstdint>
#include <span>

inline void drat_step(std::span<const int> clause, bool deletion, const auto& put) {
    put(deletion ? 'd' : 'a');
    for (const int literal : clause) {
        const auto absolute = literal < 0 ? -std::int64_t(literal) : std::int64_t(literal);
        auto code = static_cast<std::uint32_t>(2 * absolute + (literal < 0));
        while (code >= 128) {
            put(static_cast<char>((code & 127) | 128));
            code >>= 7;
        }
        put(static_cast<char>(code));
    }
    put(0);
}
