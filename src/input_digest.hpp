#pragma once

#include <openssl/sha.h>

#include <array>
#include <stdexcept>
#include <string>
#include <string_view>

#ifdef SAT_CRYPTO_PATH
#include <dlfcn.h>
#endif

inline std::string input_digest(std::string_view input) {
#ifdef SAT_CRYPTO_PATH
    // Keep the exact build dependency alive for the process's digest calls.
    struct Crypto {
        void* handle = dlopen(SAT_CRYPTO_PATH, RTLD_LOCAL | RTLD_NOW);
        decltype(&SHA256) sha = handle ? reinterpret_cast<decltype(&SHA256)>(dlsym(handle, "SHA256")) : nullptr;
        ~Crypto() {
            if (handle) {
                dlclose(handle);
            }
        }
    };
    static const Crypto crypto;
    if (!crypto.sha) {
        throw std::runtime_error("could not load the configured OpenSSL SHA256 library");
    }
    const auto sha = crypto.sha;
#else
    const auto sha = &SHA256;
#endif
    std::array<unsigned char, SHA256_DIGEST_LENGTH> digest;
    if (!sha(reinterpret_cast<const unsigned char*>(input.data()), input.size(), digest.data())) {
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
