"""Draws the protocols from a public random value that did not exist when the rules were published (RULES.md).

    python draw.py                     the draw again, from the signature in drawn.json
    python draw.py --verify            first check with drand's public key that the signature is genuine (pip install py_ecc, 20 s)
    python draw.py --round N SIGNATURE the draw from a signature that you fetched yourself

The value is a round of drand's network "quicknet" (https://docs.drand.love): a group of independent organisations signs the number of
each round together, every 3 seconds, and nobody can know a signature before its time. One round has one valid signature, and it stays public:
https://api.drand.sh/v2/beacons/quicknet/rounds/N"""

import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GENESIS, PERIOD = 1692803367, 3
KEY = ("83cf0f2896adee7eb8b5f01fcad3912212c437e0073e911fb90022d3e760183c8c4b450b6a0a6c3ac6a5776a2d1064510d1fec758c921cc22b0e17e63aaf4bcb"
       "5ed66304de9cf809bd274ca73bab4af5a6e9c76a4bc09e76eae8991ef5ece45a")
TWO_WAY, ONE_WAY = 9, 3


def round_at(unix):
    """Number of the first round that is published at this moment or later"""
    return -(-(unix - GENESIS) // PERIOD) + 1


def genuine(number, signature):
    """Is this drand's signature of that round? BLS on curve BLS12-381, signature in G1"""
    from py_ecc.bls.hash_to_curve import hash_to_G1
    from py_ecc.bls.point_compression import decompress_G1, decompress_G2
    from py_ecc.optimized_bls12_381 import G2, normalize, pairing  # noqa: F401
    sig = decompress_G1(int(signature, 16))
    key = decompress_G2((int(KEY[:96], 16), int(KEY[96:], 16)))
    msg = hash_to_G1(hashlib.sha256(number.to_bytes(8, "big")).digest(), b"BLS_SIG_BLS12381G1_XMD:SHA-256_SSWU_RO_NUL_", hashlib.sha256)
    return pairing(G2, sig) == pairing(key, msg)


def draw(signature, pool):
    """[(id, role)]: the seed is drand's randomness, SHA-256 of the signature. Every protocol gets the hash of seed and id. The smallest hashes
    of each kind are drawn. One more hash decides which end the chip plays."""
    seed = hashlib.sha256(bytes.fromhex(signature)).hexdigest()

    def h(*words):
        return hashlib.sha256(" ".join((seed,) + words).encode()).hexdigest()
    out = []
    for kind, n in (("two-way", TWO_WAY), ("one-way", ONE_WAY)):
        for e in sorted((e for e in pool if e["kind"] == kind), key=lambda e: h(e["id"]))[:n]:
            out.append((e["id"], sorted(e["roles"])[int(h(e["id"], "role"), 16) & 1]))
    return seed, out


if __name__ == "__main__":
    pool = json.load(open(os.path.join(HERE, "pool.json")))
    a = [x for x in sys.argv[1:] if x != "--verify"]
    if a[:1] == ["--round"]:
        number, signature = int(a[1]), a[2]
    else:
        d = json.load(open(os.path.join(HERE, "drawn.json")))
        number, signature = d["round"], d["signature"]
    if "--verify" in sys.argv:
        ok = genuine(number, signature)
        print(f"round {number}: the signature is", "genuine" if ok else "NOT genuine")
        if not ok:
            sys.exit(1)
    seed, drawn = draw(signature, pool)
    print("seed", seed)
    for name, role in drawn:
        print(f"{name:16} the chip is the {role}")
