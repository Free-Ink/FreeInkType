"""A small deterministic family. No external fonts or Python dependencies."""

import struct

from .field_fit import PITCH, Example, fit
from .neural_pack import BASE, STEP, assemble, read_header


def family(bold):
    samples = []
    for style in range(2 if bold else 1):
        for cp in range(33, 127):
            # Asymmetric top, three rows spelling the ID, bottom and side rails.
            rows = (
                0x36,
                0x41,
                0x41 | (cp & 62),
                0x41 | (cp >> 2 & 30),
                0x41 | (cp & 1) << 3,
                0x7F,
                0x41,
                0x41 | (style << 5),
                0x41,
            )
            advance = {123: 1023, 124: 2047, 125: 2048, 126: 3070}.get(cp, 610 + style * 30 + cp)
            scale = PITCH[(cp - 33) % len(PITCH)] if bold else 17
            samples.append(Example(BASE + STEP * style + cp, advance, scale, 1, -9, 7, 9, rows))
        for cp in (0x1E7C, 0x1EA0):
            samples.append(Example(BASE + STEP * style + cp, 650, 17, 1, -9, 7, 9, rows))
    weights = fit(samples, 128 * 1024)
    mapping = struct.pack("<HBBHBBHBBHBB", 65, 1, 0, 86, 0, 1, 0x1E7C, 0, 1, 0x1EA0, 1, 0)
    index = struct.pack("<8H", 0, 1, 1, 0, 1, 0, 1, 0)
    pairs = struct.pack("<4s4B4HI", b"GPOS", 2, 2, 1, 4, 4, 1, 0, 0, 55)
    pairs += mapping + index + struct.pack("<BBb", 1, 1, -35 if bold else -40)
    result = assemble(weights, pairs, [333, 350, 333, 350], 3 if bold else 1, bold)
    assert read_header(result) == (["regular", "bold"] if bold else ["regular"])
    return result
