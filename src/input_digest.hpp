#pragma once

#include <openssl/sha.h>

#include <array>
#include <stdexcept>
#include <string>
#include <string_view>

inline std::string input_digest(std::string_view input) {
    std::array<unsigned char, SHA256_DIGEST_LENGTH> digest;
    if (!SHA256(reinterpret_cast<const unsigned char*>(input.data()), input.size(), digest.data())) {
        throw std::runtime_error("could not hash certificate input");
    }
    constexpr std::string_view hex = "0123456789abcdef";
    std::string result;
    for (const auto byte : digest) {
        result += hex[byte >> 4];
        result += hex[byte & 0xf];
    }
    return result;
}
