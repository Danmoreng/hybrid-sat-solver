"""Generate held-out circuit, arithmetic and reduced SHA-256 source problems."""
import hashlib
from itertools import product
import random
import struct

from circuit_cases import Aag
from validate.circuit import evaluate, read_aiger

MASK = (1 << 32) - 1
IV = (0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
      0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19)
K = tuple(int(word, 16) for word in """
428a2f98 71374491 b5c0fbcf e9b5dba5 3956c25b 59f111f1 923f82a4 ab1c5ed5
d807aa98 12835b01 243185be 550c7dc3 72be5d74 80deb1fe 9bdc06a7 c19bf174
e49b69c1 efbe4786 0fc19dc6 240ca1cc 2de92c6f 4a7484aa 5cb0a9dc 76f988da
983e5152 a831c66d b00327c8 bf597fc7 c6e00bf3 d5a79147 06ca6351 14292967
27b70a85 2e1b2138 4d2c6dfc 53380d13 650a7354 766a0abb 81c2c92e 92722c85
a2bfe8a1 a81a664b c24b8b70 c76c51a3 d192e819 d6990624 f40e3585 106aa070
19a4c116 1e376c08 2748774c 34b0bcb5 391c0cb3 4ed8aa4a 5b9cca4f 682e6ff3
748f82ee 78a5636f 84c87814 8cc70208 90befffa a4506ceb bef9a3f7 c67178f2
""".split())


def words(message, rounds):
    def rotate(value, shift):
        return (value >> shift) | ((value << (32 - shift)) & MASK)

    if len(message) > 55 or not 1 <= rounds <= 64:
        raise ValueError("one SHA-256 input block with 1–64 rounds required")
    padded = message + b"\x80" + bytes(55 - len(message)) + (8 * len(message)).to_bytes(8, "big")
    schedule = list(struct.unpack(">16I", padded))
    for i in range(16, rounds):
        x, y = schedule[i - 15], schedule[i - 2]
        s0 = rotate(x, 7) ^ rotate(x, 18) ^ (x >> 3)
        s1 = rotate(y, 17) ^ rotate(y, 19) ^ (y >> 10)
        schedule.append((schedule[i - 16] + s0 + schedule[i - 7] + s1) & MASK)
    a, b, c, d, e, f, g, h = IV
    for i in range(rounds):
        s1 = rotate(e, 6) ^ rotate(e, 11) ^ rotate(e, 25)
        s0 = rotate(a, 2) ^ rotate(a, 13) ^ rotate(a, 22)
        t1 = (h + s1 + ((e & f) ^ (~e & g)) + K[i] + schedule[i]) & MASK
        t2 = (s0 + ((a & b) ^ (a & c) ^ (b & c))) & MASK
        a, b, c, d, e, f, g, h = (t1 + t2) & MASK, a, b, c, (d + t1) & MASK, e, f, g
    return tuple((x + y) & MASK for x, y in zip(IV, (a, b, c, d, e, f, g, h)))


def reference_self_check():
    rng = random.Random(123017)
    fixtures = [b"", b"abc", b"a" * 55] + [rng.randbytes(length) for length in range(56)]
    for message in fixtures:
        assert struct.pack(">8I", *words(message, 64)) == hashlib.sha256(message).digest()


class Bits(Aag):
    def conjunction(self, a, b):
        if not a or not b or a == b ^ 1:
            return 0
        if a == 1 or a == b:
            return b
        if b == 1:
            return a
        return super().conjunction(a, b)

    def xor(self, a, b):
        if a <= 1 or b <= 1:
            return a ^ b
        if a == b or a == b ^ 1:
            return a ^ b
        return super().xor(a, b)

    def add(self, left, right):
        carry = 0
        out = []
        for a, b in zip(left, right, strict=True):
            pair = self.xor(a, b)
            out.append(self.xor(pair, carry))
            carry = self.disjunction(self.conjunction(a, b), self.conjunction(pair, carry))
        return out

    def plus(self, *words):
        out = words[0]
        for word in words[1:]:
            out = self.add(out, word)
        return out


def constant(value, width=32):
    return [(value >> i) & 1 for i in range(width)]


def state_circuit(message, fixed, rounds, free):
    def rotate(x, n):
        return x[n:] + x[:n]

    def mix(x, shifts):
        return [net.xor(net.xor(a, b), c)
                for a, b, c in zip(*(rotate(x, n) for n in shifts), strict=True)]

    net = Bits(free)
    first_word = [2 * (i + 1) if i < free else bit for i, bit in enumerate(constant(fixed))]
    schedule = [first_word, constant(0x80000000), *[constant(0) for _ in range(13)], constant(32)]
    a, b, c, d, e, f, g, h = list(map(constant, IV))
    for index in range(rounds):
        choose = [net.mux(x, y, z) for x, y, z in zip(e, f, g, strict=True)]
        majority = [net.mux(x, net.disjunction(y, z), net.conjunction(y, z))
                    for x, y, z in zip(a, b, c, strict=True)]
        t1 = net.plus(h, mix(e, (6, 11, 25)), choose, constant(K[index]), schedule[index])
        t2 = net.plus(mix(a, (2, 13, 22)), majority)
        a, b, c, d, e, f, g, h = net.add(t1, t2), a, b, c, net.add(d, t1), e, f, g
    all_outputs = [bit for x, original in zip((a, b, c, d, e, f, g, h), IV, strict=True)
                   for bit in net.add(x, constant(original))]
    net.write(message, all_outputs)


def reduced_hash(directory, rounds, free, seed, sat):
    if not 1 <= rounds <= 4 or not 1 <= free <= 24 or (not sat and rounds != 1):
        raise ValueError("unsupported reduced-hash fixture")
    rng = random.Random(seed)
    planted = rng.getrandbits(32)
    free_mask = (1 << free) - 1
    fixed = planted & ~free_mask
    source = directory / "left.aag"
    state_circuit(source, fixed, rounds, free)
    graph = read_aiger(source)
    for message in [planted, fixed, fixed | free_mask, *(fixed | rng.getrandbits(free) for _ in range(4))]:
        expected = [bool(bit) for value in words(message.to_bytes(4, "big"), rounds) for bit in constant(value)]
        assert evaluate(graph, [bool(message & (1 << i)) for i in range(free)]) == expected
    positions = list(range(free)) + list(range(128, 132)) if sat else [0, 32]
    result = words(planted.to_bytes(4, "big"), rounds)
    targets = [(result[i // 32] >> (i % 32)) & 1 for i in positions]
    if not sat:
        targets[-1] ^= 1
    return (
        {"expect": [f"{i}={v}" for i, v in zip(positions, targets, strict=True)]},
        {"fixed_message_hex": f"{fixed:08x}", "free_mask_hex": f"{free_mask:08x}",
         "message_bytes": 4, "message_order": "big endian", "padding": "FIPS 180-4 one block",
         "chaining_words_hex": [f"{value:08x}" for value in IV],
         "output": "feed-forward compression state, eight words, each indexed LSB first",
         "constrained_output_bits": positions, "planted_message_hex": f"{planted:08x}" if sat else None},
    )


def multiplication(net, left, right, reverse=False):
    width = 2 * len(left)
    rows = []
    for i, bit in enumerate(right):
        row = [0] * i + [net.conjunction(bit, wire) for wire in left]
        rows.append(row + [0] * (width - len(row)))
    return net.plus(*(rows[::-1] if reverse else rows))


def multiplier(directory, width, target=None):
    a = [2 * (i + 1) for i in range(width)]
    b = [2 * (i + width + 1) for i in range(width)]
    net = Bits(2 * width)
    outputs = multiplication(net, a, b)
    if target is None:
        right = Bits(2 * width)
        net.write(directory / "left.aag", outputs)
        right.write(directory / "right.aag", multiplication(right, b, a, reverse=True))
        verify_multiplier(directory / "left.aag", width)
        verify_multiplier(directory / "right.aag", width)
        return {"miter": "right.aag"}
    for operand in (a, b):
        nontrivial = 0
        for high in operand[1:]:
            nontrivial = net.disjunction(nontrivial, high)
        outputs.extend([operand[0], nontrivial])
    net.write(directory / "left.aag", outputs)
    verify_multiplier(directory / "left.aag", width, target)
    return {"expect": [f"{i}={v}" for i, v in enumerate(constant(target, 2 * width) + [1] * 4)]}


def verify_multiplier(path, width, target=None):
    graph = read_aiger(path)
    found = False
    for a, b in product(range(1 << width), repeat=2):
        values = evaluate(graph, list(map(bool, constant(a, width) + constant(b, width))))
        assert values[:2 * width] == list(map(bool, constant(a * b, 2 * width)))
        if target is not None:
            assert values[-4:] == [bool(a & 1), a >= 2, bool(b & 1), b >= 2]
            found |= a * b == target and all(values[-4:])
    assert target is None or found


def mux_miter(directory, mutant):
    left, right = Aag(5), Aag(5)
    out = left.mux(2, 4, 6)
    # One side uses the consensus term; the mutant changes the otherwise input.
    other = 8 if mutant else 6
    dnf = right.disjunction(right.conjunction(2, 4), right.conjunction(3, other))
    dnf = right.disjunction(dnf, right.conjunction(4, other))
    left.write(directory / "left.aag", [out, out ^ 1, 10])
    right.write(directory / "right.aag", [dnf, dnf ^ 1, 10])
    return {"miter": "right.aag"}
