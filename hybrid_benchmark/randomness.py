"""Stateless SHA256 keyed draws; consumption order has no effect."""
import hashlib
import json


def uniform(seed: int, stream: str, *key) -> float:
    payload = json.dumps(["rng-v1", seed, stream, key], separators=(",", ":"), allow_nan=False)
    bits = int.from_bytes(hashlib.sha256(payload.encode()).digest()[:8], "big") >> 11
    return bits / (1 << 53)
