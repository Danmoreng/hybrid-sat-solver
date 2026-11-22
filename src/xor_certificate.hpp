#pragma once

#include "algebra/xor.hpp"

#include <tracer.hpp>

#include <fstream>
#include <optional>
#include <string_view>
#include <unordered_map>

class XorCertificate final : public CaDiCaL::Tracer {
public:
    XorCertificate(const char* path, std::string_view digest, bool native,
                   std::span<const int> assumptions, std::size_t base_clauses, bool binary);
    void origins(const std::vector<parity::Equation>& equations);
    void expect_lemma(const parity::Lemma& lemma);
    void finish();
    void add_original_clause(std::int64_t id, bool redundant, const std::vector<int>& clause,
                             bool restored) override;
    void add_derived_clause(std::int64_t id, bool redundant, int witness, const std::vector<int>& clause,
                            const std::vector<std::int64_t>& hints) override;

private:
    std::ofstream out_;
    std::unordered_map<std::int64_t, std::size_t> ids_;
    std::size_t base_count_, base_seen_ = 0, next_;
    bool binary_;
    std::optional<parity::Lemma> pending_;
};
