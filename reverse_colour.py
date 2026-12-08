"""Colour for the MotS -> Jedi Knight bridge: tinted 16-bit materials.

Jedi Knight lights a world corner and a model vertex with one intensity.
MotS stores red, green and blue as well, and its rooms take their colour from
those channels. The bridge keeps the brightness as one intensity (the peak
channel); this module keeps the colour by multiplying a material's texels by
the light's chroma, the light colour divided by its peak, and storing the
result as a 16-bit RGB565 material. The engine then draws
texture x chroma x peak, which is what MotS draws when a surface's light has
one colour across its corners.

Indexed materials stay indexed where a 16-bit copy would change how they look:
materials that are mostly the colormap's fullbright entries (lamps and panels
glow from the colormap's light table, which a 16-bit texture does not use) and
colour-keyed materials. Grey-lit surfaces keep their original materials too.
That is the same mix the SOTE campaign uses: 16-bit where it reads better,
indexed where the indexed path is brighter.

The 16-bit layout and the RGB565 packing match RED's mat-convert-16bit
byte for byte, so either tool can check the other.
"""
import math
import re
import struct
from collections import Counter

QUANT = 16                       # chroma steps per channel
CAP = 8                          # tints kept per material per level
FULLBRIGHT_LIMIT = 0.10          # share of fullbright texels that keeps a material indexed
CMP_HEADER = 64
CMP_PALETTE = 768
CMP_LEVELS = 64
SKY = 0x200 | 0x400              # horizon and ceiling sky surface flags


class ColourError(ValueError):
    pass


def parse_cmp(data):
    """Palette and the 64 light-level translation tables of a colormap."""
    need = CMP_HEADER + CMP_PALETTE + CMP_LEVELS * 256
    if data[:4] != b'CMP ' or len(data) < need:
        raise ColourError('Not a complete CMP')
    palette = [tuple(data[CMP_HEADER + 3 * i:CMP_HEADER + 3 * i + 3]) for i in range(256)]
    base = CMP_HEADER + CMP_PALETTE
    levels = [data[base + 256 * level:base + 256 * (level + 1)] for level in range(CMP_LEVELS)]
    return palette, levels


def fullbright(palette, levels):
    """Entries every light level maps to themselves, black excluded (RED's cmpFullbrightIndices)."""
    return [palette[i] != (0, 0, 0) and all(level[i] == i for level in levels) for i in range(256)]


def parse_mat(data):
    """An 8-bit indexed texture MAT as cels of mip index bytes, or None for anything else.

    Colour MATs, true-colour MATs and records that share textures are left alone.
    """
    if len(data) < 76 or data[:4] != b'MAT ':
        raise ColourError('Not a MAT')
    version, kind, records, textures = struct.unpack_from('<4i', data, 4)
    mode, bpp = struct.unpack_from('<2i', data, 20)
    if kind != 2 or bpp != 8 or mode not in (0, 3) or records != textures or records <= 0:
        return None
    cursor = 76 + 40 * records
    cels = []
    for _ in range(textures):
        if cursor + 24 > len(data):
            raise ColourError('Truncated MAT texture header')
        width, height, keyed, _, _, mips = struct.unpack_from('<6i', data, cursor)
        cursor += 24
        if width <= 0 or height <= 0 or mips <= 0:
            raise ColourError('Invalid MAT texture size')
        levels = []; w, h = width, height
        for _ in range(mips):
            if w <= 0 or h <= 0 or cursor + w * h > len(data):
                raise ColourError('Truncated MAT mipmap')
            levels.append(data[cursor:cursor + w * h]); cursor += w * h
            w //= 2; h //= 2
        cels.append({'width': width, 'height': height, 'keyed': bool(keyed & 1), 'mips': levels})
    return cels


def fullbright_share(cels, bright):
    """Share of mip-0 texels, over all cels, that are fullbright entries."""
    total = sum(len(cel['mips'][0]) for cel in cels)
    return sum(bright[index] for cel in cels for index in cel['mips'][0]) / total


def lround(value):
    """C's lround for the non-negative values used here (half away from zero)."""
    return int(math.floor(value + 0.5))


def quantize_bits(value, top):
    return min(top, max(0, lround(value * top / 255.0)))


def pack_rgb565(r, g, b):
    """RED's packRgb565NeutralAware: a grey keeps green's 6 bits next to red and blue."""
    r5 = quantize_bits(r, 31); g6 = quantize_bits(g, 63); b5 = quantize_bits(b, 31)
    if r == g == b and r5 == b5:
        dec5 = (r5 * 255 + 15) // 31
        lo = min(2 * r5, 63); hi = min(2 * r5 + 1, 63)
        dec6 = lambda v: (v * 255 + 31) // 63
        g6 = hi if abs(dec6(hi) - dec5) < abs(dec6(lo) - dec5) else lo
    return (r5 << 11) | (g6 << 5) | b5


def pack_argb1555(r, g, b, opaque):
    if not opaque:
        return 0
    return 0x8000 | (quantize_bits(r, 31) << 10) | (quantize_bits(g, 31) << 5) | quantize_bits(b, 31)


def tinted(colour, tint):
    return tuple(min(255, lround(channel * factor)) for channel, factor in zip(colour, tint))


def tint_mat(cels, palette, tint):
    """A 16-bit MAT of every cel and mip, each palette colour multiplied by tint.

    The layout is RED's mat-convert-16bit output: RGB565 unless a cel is colour
    keyed and uses index 0, then ARGB1555 with index 0 transparent.
    """
    if any(not 0.0 <= factor <= 1.0 for factor in tint):
        raise ColourError('Tint channels must lie in [0, 1]')
    keyed = any(cel['keyed'] for cel in cels)
    argb = keyed and any(0 in mip for cel in cels for mip in cel['mips'])
    out = bytearray(b'MAT ')
    out += struct.pack('<4i', 0x32, 2, len(cels), len(cels))
    if argb:
        out += struct.pack('<14i', 2, 16, 5, 5, 5, 10, 5, 0, 3, 3, 3, 1, 15, 7)
    else:
        out += struct.pack('<14i', 1, 16, 5, 6, 5, 11, 5, 0, 3, 2, 3, 0, 0, 0)
    for index in range(len(cels)):
        out += struct.pack('<2i4I2iIi', 8, 0, *([0x3F800000] * 4), 0, 0, 0xBFF78482, index)
    colours = [tinted(colour, tint) for colour in palette]
    for cel in cels:
        out += struct.pack('<6i', cel['width'], cel['height'], 1 if argb else 0, 0, 0, len(cel['mips']))
        for mip in cel['mips']:
            if argb:
                words = [pack_argb1555(*colours[i], i != 0) for i in mip]
            else:
                words = [pack_rgb565(*colours[i]) for i in mip]
            out += struct.pack('<%dH' % len(words), *words)
    return bytes(out)


def chroma(samples):
    """Quantized chroma of the mean of clamped (r, g, b) samples, or None.

    None for a dark or grey light: every channel rounds to the peak.
    Channels are integers out of QUANT, so the tint is exact in binary.
    """
    if not samples:
        return None
    means = [sum(sample[c] for sample in samples) / len(samples) for c in range(3)]
    peak = max(means)
    if peak <= 1e-6:
        return None
    steps = tuple(lround(mean / peak * QUANT) for mean in means)
    return None if steps == (QUANT,) * 3 else steps


def factors(steps):
    return tuple(step / QUANT for step in steps)


def merge_tints(weights, cap=CAP):
    """Fold a material's tints to at most cap, nearest pair first.

    weights maps chroma steps to how many surfaces (or model faces) use them.
    The merged tint is the weighted mean, scaled so its peak channel is QUANT
    again. Returns {original steps: kept steps}; kept steps equal to
    (QUANT, QUANT, QUANT) mean the original material.
    """
    members = {steps: {steps} for steps in weights}
    weights = dict(weights)
    while len(weights) > cap:
        keys = sorted(weights)
        best = None
        for i, left in enumerate(keys):
            for right in keys[i + 1:]:
                distance = sum((a - b) ** 2 for a, b in zip(left, right))
                if best is None or distance < best[0]:
                    best = (distance, left, right)
        _, left, right = best
        wl, wr = weights.pop(left), weights.pop(right)
        mean = [(a * wl + b * wr) / (wl + wr) for a, b in zip(left, right)]
        peak = max(mean)
        merged = tuple(lround(value / peak * QUANT) for value in mean)
        weights[merged] = weights.get(merged, 0) + wl + wr
        members[merged] = members.pop(left) | members.pop(right) | members.get(merged, set())
    return {original: kept for kept, group in members.items() for original in group}


SURFACES = re.compile(r'^World surfaces\s+(\d+)\s*$', re.M | re.I)


LIT_MODES = ('2', '3')            # diffuse and Gouraud: the modes that read corner light


def sector_extra_light(value):
    """Per surface index, its sector's EXTRA LIGHT."""
    section = re.search(r'^Section:\s*SECTORS.*?(?=^Section:)', value, re.I | re.M | re.S)
    if not section:
        raise ColourError('Missing sectors')
    extra = {}; light = None
    for line in section.group(0).splitlines():
        words = line.split('#', 1)[0].split()
        head = [word.upper() for word in words]
        if head[:1] == ['SECTOR']:
            light = None
        elif head[:2] == ['EXTRA', 'LIGHT'] and len(words) == 3:
            light = float(words[2])
        elif head[:1] == ['SURFACES'] and len(words) == 3:
            if light is None:
                raise ColourError('Sector surfaces before its extra light')
            first, count = int(words[1]), int(words[2])
            for index in range(first, first + count):
                extra[index] = light
    return extra


def surface_lights(value):
    """MotS surface rows as (material, surface flags, geometry mode, [(r, g, b)]).

    Each corner is the light the renderer reaches: the stored channel plus the
    surface's and its sector's extra light, clamped to [0, 1]. Surfaces whose
    light mode does not read corner light carry no samples.
    """
    start = SURFACES.search(value)
    if not start:
        raise ColourError('Missing surfaces')
    sector_extra = sector_extra_light(value)
    wanted = int(start.group(1)); out = []
    for line in value[start.end():].splitlines():
        if len(out) == wanted:
            break
        tokens = line.split('#', 1)[0].split()
        if not tokens or not re.fullmatch(r'\d+:', tokens[0]):
            continue
        count = int(tokens[9]); samples = tokens[10 + count:]
        if len(samples) != 4 * count:
            raise ColourError('Surface colour needs MotS four-channel lighting')
        rgb = []
        if tokens[5] in LIT_MODES:
            extra = float(tokens[8]) + sector_extra.get(len(out), 0.0)
            rgb = [tuple(min(1.0, max(0.0, float(samples[i + c]) + extra)) for c in (1, 2, 3))
                   for i in range(0, len(samples), 4)]
        out.append((int(tokens[1]), int(tokens[2], 16), int(tokens[4]), rgb))
    if len(out) != wanted:
        raise ColourError('Truncated surfaces')
    return out


def retarget_surfaces(value, materials):
    """Point surface rows at new material indices: {surface index: material index}."""
    start = SURFACES.search(value)
    lines = value[start.end():].splitlines(keepends=True)
    wanted = int(start.group(1)); seen = 0; changed = 0
    for index, line in enumerate(lines):
        if seen == wanted:
            break
        body, hash_, comment = line.partition('#')
        tokens = body.split()
        if not tokens or not re.fullmatch(r'\d+:', tokens[0]):
            continue
        if seen in materials:
            match = re.match(r'(\s*\d+:\s*)(-?\d+)', line)
            lines[index] = match.group(1) + str(materials[seen]) + line[match.end():]
            changed += 1
        seen += 1
    if changed != len(materials):
        raise ColourError('Surface retarget missed rows')
    return value[:start.end()] + ''.join(lines)
