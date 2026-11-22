#include "xor_certificate.hpp"

#include <array>
#include <numeric>
#include <stdexcept>

namespace {
void list(std::ostream& out, const auto& values) {
    for (const auto value : values) {
        out << value << ' ';
    }
    out << '0';
}

void binary_number(std::ostream& out, std::uint64_t value) {
    std::array<char, 10> bytes;
    std::size_t size = 0;
    while (value >= 128) {
        bytes[size++] = static_cast<char>((value & 127) | 128);
        value >>= 7;
    }
    bytes[size++] = static_cast<char>(value);
    out.write(bytes.data(), size);
}

std::uint64_t binary_id(std::uint64_t value) {
    return 2 * value;
}

std::uint64_t binary_literal(int lit) {
    const auto magnitude = lit < 0 ? -std::int64_t(lit) : std::int64_t(lit);
    return 2 * std::uint64_t(magnitude) + unsigned(lit < 0);
}

void binary_list(std::ostream& out, const auto& values, const auto& encode) {
    for (const auto item : values) {
        binary_number(out, encode(item));
    }
    out.put(0);
}
}

XorCertificate::XorCertificate(const char* path, std::string_view digest, bool native,
                               std::span<const int> assumptions, std::size_t base_clauses, bool binary)
    : out_(path, std::ios::binary), base_count_(base_clauses), next_(base_clauses + 1), binary_(binary) {
    out_.exceptions(std::ios::badbit | std::ios::failbit);
    out_ << "hybrid-xlrup " << (binary_ ? 2 : 1) << ' ' << digest << ' ' << unsigned(native) << '\n'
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
        auto lits = row.vars;
        if (!row.rhs) {
            lits.front() = -lits.front();
        }
        if (binary_) {
            out_.write(native ? "xo" : "xi", 2);
            binary_number(out_, binary_id(index + 1));
            binary_list(out_, lits, binary_literal);
            if (!native) {
                binary_list(out_, row.clauses, binary_id);
            }
        } else {
            out_ << (native ? "o x " : "i x ") << index + 1 << ' ';
            list(out_, lits);
            if (!native) {
                out_ << ' ';
                list(out_, row.clauses);
            }
            out_ << '\n';
        }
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
    write_lemma(next_++, *pending_);
    pending_.reset();
}

void XorCertificate::write_lemma(std::size_t proof_id, const parity::Lemma& lemma) {
    if (binary_) {
        out_.write("xc", 2);
        binary_number(out_, binary_id(proof_id));
        binary_list(out_, lemma.clause, binary_literal);
        binary_list(out_, lemma.origins, [](auto origin) { return binary_id(origin + 1); });
    } else {
        out_ << "i cx " << proof_id << ' ';
        list(out_, lemma.clause);
        out_ << ' ';
        for (auto origin : lemma.origins) {
            out_ << origin + 1 << ' ';
        }
        out_ << "0\n";
    }
}

void XorCertificate::graph_conflict(const char* path, std::string_view digest, bool native,
                                    std::span<const int> assumptions, std::size_t base_clauses,
                                    bool binary, const std::vector<parity::Equation>& selected) {
    XorCertificate certificate(path, digest, native, assumptions, base_clauses, binary);
    certificate.base_seen_ = base_clauses;
    certificate.origins(selected);
    parity::Lemma contradiction;
    contradiction.origins.resize(selected.size());
    std::iota(contradiction.origins.begin(), contradiction.origins.end(), 0);
    certificate.write_lemma(base_clauses + 1, contradiction);
    certificate.finish();
}

void XorCertificate::add_derived_clause(std::int64_t id, bool, int witness,
                                        const std::vector<int>& clause,
                                        const std::vector<std::int64_t>& hints) {
    if (witness || !ids_.emplace(id, next_).second) {
        throw std::runtime_error("CaDiCaL emitted a non-LRUP step or repeated a proof ID");
    }
    const auto proof_id = next_++;
    if (binary_) {
        out_.put('a');
        binary_number(out_, binary_id(proof_id));
        binary_list(out_, clause, binary_literal);
        binary_list(out_, hints, [&](auto id) { return binary_id(ids_.at(id)); });
    } else {
        out_ << proof_id << ' ';
        list(out_, clause);
        out_ << ' ';
        for (const auto hint : hints) {
            out_ << ids_.at(hint) << ' ';
        }
        out_ << "0\n";
    }
}

void XorCertificate::finish() {
    if (pending_) {
        throw std::runtime_error("pending algebra lemma at the end of the proof");
    }
    out_.close();
}
