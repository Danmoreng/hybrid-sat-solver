#include "xor_certificate.hpp"

#include <stdexcept>

namespace {
void list(std::ostream& out, const auto& values) {
    for (const auto value : values) {
        out << value << ' ';
    }
    out << '0';
}
}

XorCertificate::XorCertificate(const char* path, std::string_view digest, bool native,
                               std::span<const int> assumptions, std::size_t base_clauses)
    : out_(path, std::ios::binary), base_count_(base_clauses), next_(base_clauses + 1) {
    out_.exceptions(std::ios::badbit | std::ios::failbit);
    out_ << "hybrid-xlrup 1 " << digest << ' ' << unsigned(native) << '\n'
         << "assumptions ";
    list(out_, assumptions);
    out_ << '\n';
}

void XorCertificate::origins(const std::vector<parity::Equation>& equations) {
    if (base_seen_ != base_count_) {
        throw std::runtime_error("incomplete CaDiCaL original-clause trace");
    }
    for (std::size_t index = 0; index < equations.size(); ++index) {
        const auto& row = equations[index];
        if (row.vars.empty()) {
            continue;
        }
        const bool native = row.clauses.empty();
        out_ << (native ? "o x " : "i x ") << index + 1 << ' ';
        auto lits = row.vars;
        if (!row.rhs) {
            lits.front() = -lits.front();
        }
        list(out_, lits);
        if (!native) {
            out_ << ' ';
            list(out_, row.clauses);
        }
        out_ << '\n';
    }
}

void XorCertificate::expect_lemma(const parity::Lemma& lemma) {
    if (pending_) {
        throw std::runtime_error("previous algebra lemma is missing from proof trace");
    }
    pending_ = lemma;
}

void XorCertificate::add_original_clause(std::int64_t id, bool, const std::vector<int>& clause,
                                         bool restored) {
    if (restored && ids_.contains(id)) {
        // RUP only. Earlier checked clauses can remain available in the proof.
        return;
    }
    if (base_seen_ < base_count_) {
        if (!ids_.emplace(id, ++base_seen_).second) {
            throw std::runtime_error("duplicate original clause proof ID");
        }
        return;
    }
    if (!pending_ || pending_->clause != clause || !ids_.emplace(id, next_).second) {
        throw std::runtime_error("unjustified CaDiCaL external clause");
    }
    out_ << "i cx " << next_++ << ' ';
    list(out_, clause);
    out_ << ' ';
    for (auto origin : pending_->origins) {
        out_ << origin + 1 << ' ';
    }
    out_ << "0\n";
    pending_.reset();
}

void XorCertificate::add_derived_clause(std::int64_t id, bool, int witness,
                                        const std::vector<int>& clause,
                                        const std::vector<std::int64_t>& hints) {
    if (witness || !ids_.emplace(id, next_).second) {
        throw std::runtime_error("CaDiCaL emitted a non-LRUP step or repeated a proof ID");
    }
    out_ << next_++ << ' ';
    list(out_, clause);
    out_ << ' ';
    for (const auto hint : hints) {
        out_ << ids_.at(hint) << ' ';
    }
    out_ << "0\n";
}

void XorCertificate::finish() {
    if (pending_) {
        throw std::runtime_error("pending algebra lemma at the end of the proof");
    }
    out_.close();
}
