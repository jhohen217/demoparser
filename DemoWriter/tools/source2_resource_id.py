"""Compute the Source 2 resource ID for a normalized resource path.

Matches the MurmurHash64B/0xEDABCDEF path used by HLAE's resource-system
precache helper. Paths are lowercased and use forward slashes.
"""
import argparse
import struct


MASK = 0xFFFFFFFF
M = 0x5BD1E995
SEED = 0xEDABCDEF


def resource_id(path: str) -> int:
    key = path.replace('\\', '/').lower().encode('utf-8')
    length = len(key)
    h1 = (SEED ^ length) & MASK
    h2 = 0
    at = 0
    while length >= 8:
        k1, k2 = struct.unpack_from('<II', key, at)
        k1 = (k1 * M) & MASK
        k1 ^= k1 >> 24
        k1 = (k1 * M) & MASK
        h1 = ((h1 * M) & MASK) ^ k1
        k2 = (k2 * M) & MASK
        k2 ^= k2 >> 24
        k2 = (k2 * M) & MASK
        h2 = ((h2 * M) & MASK) ^ k2
        at += 8
        length -= 8
    if length >= 4:
        k1 = struct.unpack_from('<I', key, at)[0]
        k1 = (k1 * M) & MASK
        k1 ^= k1 >> 24
        k1 = (k1 * M) & MASK
        h1 = ((h1 * M) & MASK) ^ k1
        at += 4
        length -= 4
    if length:
        for i in range(length):
            h2 ^= key[at + i] << (8 * i)
        h2 = (h2 * M) & MASK
    h1 = ((h1 ^ (h2 >> 18)) * M) & MASK
    h2 = ((h2 ^ (h1 >> 22)) * M) & MASK
    h1 = ((h1 ^ (h2 >> 17)) * M) & MASK
    h2 = ((h2 ^ (h1 >> 19)) * M) & MASK
    return (h1 << 32) | h2


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('path', nargs='+')
    args = ap.parse_args()
    for path in args.path:
        print(f'0x{resource_id(path):016X} {path}')
