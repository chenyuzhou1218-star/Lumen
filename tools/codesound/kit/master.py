"""The last stage of a song: a tone in the usual range, a loudness measured the way the platforms measure it, and peaks held without distortion.

Loudness is ITU-R BS.1770 (LUFS, with its two gates): the number that video sites, music services and broadcasters all use. Everything is plain Python,
so the work is done on blocks of samples wherever the ear cannot tell the difference.
"""
from __future__ import annotations

import math

import listen
import synth

LEVELS = {'轻柔': -20.0, '标准': -16.0, '平台': -14.0, '响亮': -12.0}  # LUFS
CEILING = 10 ** (-1.3 / 20)  # as a sample; what a converter makes between the samples stays under -1 dB
BLOCK = 64


def _k_weighting(sr: int) -> tuple:
    """The two filters of BS.1770 for any sample rate: the head's shelf and the low cut."""
    k = math.tan(math.pi * 1681.974450955533 / sr)
    q, vh = .7071752369554196, 10 ** (3.999843853973347 / 20)
    vb = vh ** .4996667741545416
    a0 = 1 + k / q + k * k
    shelf = ((vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0)
    k = math.tan(math.pi * 38.13547087602444 / sr)
    q = .5003270373238773
    a0 = 1 + k / q + k * k
    return shelf, (2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0)


def _block_energy(buf: list, sr: int) -> list:
    """The K-weighted energy of every tenth of a second."""
    (b0, b1, b2, a1, a2), (c1, c2) = _k_weighting(sr)
    step = sr // 10
    x1 = x2 = y1 = y2 = z1 = z2 = 0.0
    out = []
    for start in range(0, len(buf) - step + 1, step):
        total = 0.0
        for x in buf[start:start + step]:
            y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            z = y - 2 * y1 + y2 - c1 * z1 - c2 * z2
            x2, x1, y2, y1, z2, z1 = x1, x, y1, y, z1, z
            total += z * z
        out.append(total / step)
    return out


def loudness(left: list, right: list, sr: int) -> float:
    """Integrated loudness in LUFS. -120 for silence."""
    if sr >= 40000:  # every pair becomes one sample: half the work, and a difference of a few hundredths
        left = [(a + b) * .5 for a, b in zip(left[0::2], left[1::2])]
        right = [(a + b) * .5 for a, b in zip(right[0::2], right[1::2])]
        sr //= 2
    tenths = [a + b for a, b in zip(_block_energy(left, sr), _block_energy(right, sr))]
    if len(tenths) < 4:
        whole = sum(tenths) / len(tenths) if tenths else (sum(a * a + b * b for a, b in zip(left, right)) / max(1, len(left)))
        return -.691 + 10 * math.log10(whole) if whole > 1e-12 else -120.0
    blocks = [sum(tenths[i:i + 4]) / 4 for i in range(len(tenths) - 3)]
    heard = [e for e in blocks if e > 10 ** ((-70 + .691) / 10)]
    if not heard:
        return -120.0
    gate = sum(heard) / len(heard) / 10
    kept = [e for e in heard if e > gate]
    return -.691 + 10 * math.log10(sum(kept) / len(kept))


def true_peak(left: list, right: list) -> float:
    """The highest point of the curve through the samples (four points between each pair), as a plain factor. Only the loud places are looked at."""
    top = max(max(map(abs, left), default=0.0), max(map(abs, right), default=0.0))
    if top < 1e-6:
        return top
    taps = []
    for part in (.25, .5, .75):
        row = [(math.sin(math.pi * (k - part)) / (math.pi * (k - part))) * (.5 + .5 * math.cos(math.pi * (k - part) / 6)) for k in range(-5, 7)]
        total = sum(row)
        taps.append([v / total for v in row])
    best = top
    near = top * .86
    for buf in (left, right):
        n = len(buf)
        for start in range(0, n, BLOCK):
            part = buf[start:start + BLOCK]
            if max(map(abs, part)) < near:
                continue
            for i in range(max(5, start), min(n - 7, start + BLOCK)):
                if abs(buf[i]) < near and abs(buf[i + 1]) < near:
                    continue
                around = buf[i - 5:i + 7]
                for row in taps:
                    v = abs(sum(a * b for a, b in zip(around, row)))
                    if v > best:
                        best = v
    return best


def limit(left: list, right: list, sr: int, gain: float, ceiling: float = CEILING, wrap: bool = False) -> tuple:
    """Louder by `gain`, and turned down for the few milliseconds around a peak that would be too high. (left, right, the most it took off in dB)
    wrap: the end meets the start again, as in a game, so the turning down goes round the corner too."""
    n = len(left)
    points = [1.0] * (n // BLOCK + 2)
    for k in range(n // BLOCK + 1):
        a, b = left[k * BLOCK:(k + 1) * BLOCK], right[k * BLOCK:(k + 1) * BLOCK]
        if not a:
            break
        top = max(max(a), -min(a), max(b), -min(b)) * gain
        if top > ceiling:
            need = ceiling / top
            points[k] = min(points[k], need)  # both ends of the block are low enough, so is everything between them
            points[k + 1] = min(points[k + 1], need)
    lowest = min(points)
    if lowest >= 1.0:
        return [x * gain for x in left], [x * gain for x in right], 0.0
    down, up = BLOCK / (.004 * sr), BLOCK / (.16 * sr)  # there in 4 ms, back in 160
    size = len(points)
    if wrap:
        points[0] = points[-1] = points[-2] = min(points[0], points[-1], points[-2])
        points = points * 3
    for k in range(len(points) - 2, -1, -1):
        points[k] = min(points[k], points[k + 1] + down)
    for k in range(1, len(points)):
        points[k] = min(points[k], points[k - 1] + up)
    if wrap:
        points = points[size:2 * size]
    out_l, out_r = [], []
    steps = [i / BLOCK for i in range(BLOCK)]
    for k in range(n // BLOCK + 1):
        a, b = left[k * BLOCK:(k + 1) * BLOCK], right[k * BLOCK:(k + 1) * BLOCK]
        g0, g1 = points[k] * gain, points[k + 1] * gain
        if g0 == g1:
            out_l += [x * g0 for x in a]
            out_r += [x * g0 for x in b]
        else:
            d = g1 - g0
            out_l += [x * (g0 + d * s) for x, s in zip(a, steps)]
            out_r += [x * (g0 + d * s) for x, s in zip(b, steps)]
    return out_l, out_r, round(-20 * math.log10(lowest), 1)


FILTERS = {'低音': ('low_shelf', 190, .7), '低中': ('peak', 430, .75), '中频': ('peak', 1400, .75), '高中': ('peak', 3700, .75), '高频': ('high_shelf', 6500, .7)}


def balance(left: list, right: list, sr: int, usual: dict, wrap: bool = False, most: float = 6.0) -> tuple:
    """Gentle tone control towards the usual share of each band, never more than `most` dB: what a mastering engineer does first. (left, right, {band: dB})"""
    mono = [(a + b) * .5 for a, b in zip(left, right)]
    energy = listen.band_energy(mono, sr)
    if sum(energy.values()) < 1e-9:
        return left, right, {}
    gains = dict.fromkeys(energy, 0.0)
    for _ in range(40):
        now = {b: e * 10 ** (gains[b] / 10) for b, e in energy.items()}
        whole = sum(now.values())
        for b, (lo, hi) in usual.items():
            share = 10 * math.log10(max(now[b], 1e-12) / whole)
            if share > hi - 1:
                gains[b] = max(-most, gains[b] - .4 * (share - hi + 1))
            elif share < lo + 1 and b not in ('超低', '高频') and share > lo - 14:  # what is not there at all cannot be turned up
                gains[b] = min(most, gains[b] + .4 * (lo + 1 - share))
    gains['低音'] = min(gains['低音'], gains['超低']) if gains['超低'] < 0 else gains['低音']
    done = {}
    lead_in = min(len(left), sr // 4) if wrap else 0  # the filters start as if the music had been round once already
    if lead_in:
        left, right = left[-lead_in:] + left, right[-lead_in:] + right
    for band, (kind, freq, q) in FILTERS.items():
        g = gains[band]
        if abs(g) < .8 or freq > sr * .4:
            continue
        left, right = synth.biquad(left, kind, freq, sr, q, g), synth.biquad(right, kind, freq, sr, q, g)
        done[band] = round(g, 1)
    return left[lead_in:], right[lead_in:], done


def finish(left: list, right: list, sr: int, level: float, even: bool, usual: dict, wrap: bool = False) -> tuple:
    """(left, right, what was done)"""
    did = {}
    if even:
        tone: dict = {}
        for most in (6.0, 3.0):  # the filters reach into each other's bands: look once more after the first turn
            left, right, done = balance(left, right, sr, usual, wrap, most)
            tone = {b: round(tone.get(b, 0) + done.get(b, 0), 1) for b in {**tone, **done}}
            if not done:
                break
        if tone:
            did['tone_db'] = tone
    now = loudness(left, right, sr)
    if now <= -100:
        return left, right, {}
    gain = 10 ** ((level - now) / 20)
    left_out, right_out, taken = limit(left, right, sr, gain, wrap=wrap)
    for _ in range(3):  # holding the peaks takes some loudness away: give it back, as long as it does not squash the music
        if taken < 1 or taken > 7:
            break
        again = loudness(left_out, right_out, sr)
        if again > level - .3:
            break
        gain *= 10 ** ((level - again) / 20)
        left_out, right_out, taken = limit(left, right, sr, gain, wrap=wrap)
    top = true_peak(left_out, right_out)
    if top > 10 ** (-1 / 20):
        trim = 10 ** (-1 / 20) / top
        left_out, right_out = [x * trim for x in left_out], [x * trim for x in right_out]
    did['limited_db'] = taken
    return left_out, right_out, did
