"""Local reference model for video luma. Never imported by color.apply.

v14.4.0 gives the four gain levels, high-rate increment, cap, and two
sharpening reductions. ISO transitions, rounding and this edge-aware
spatial kernel are local, explicit experiment parameters. No ISP writes.
https://github.com/YuYue1208/gfx-cinema-firmware/blob/v14.4.0/CHANGELOG.md
"""
from dataclasses import dataclass

RATES = (23976, 24000, 25000, 29970, 30000, 50000, 59940, 60000)


@dataclass(frozen=True)
class NR:
    gain8: int
    strength: int
    sharp8: int


def plan(*, mode, iso, fps_milli, base, movie, dr=100, cuts=(1600, 3200, 6400)):
    """Return None when the plane is not eligible or observations are missing.

    mode is 'flog2c' or plain 'og'. Callers must already have excluded HLG,
    film simulation, stills, playback, a mode transition and unknown inputs.
    gain8/8 scales the stock YNR value. sharp8/8 scales the old detail gain.
    """
    if (movie is not True or any(type(v) is not int for v in (iso, fps_milli, base, dr))
            or fps_milli not in RATES or not 1 <= iso <= 102400 or not 1 <= base <= 120
            or dr not in (100, 200, 400)):
        return None
    fast = fps_milli >= 50000
    if mode == "flog2c":
        if (len(cuts) != 3 or any(type(x) is not int for x in cuts)
                or not 0 < cuts[0] < cuts[1] < cuts[2]):
            raise ValueError("Expected three increasing ISO transitions")
        tier = sum(iso >= x for x in cuts)
        gain = 10 + tier + fast
        sharp = 6 if tier >= 2 else 7
    elif mode == "og" and (fast or (dr == 400 and iso == 1600)):
        gain, sharp = 9, 8  # one increment even for overlapping conditions
    else:
        return None
    return NR(gain, min(120, (base * gain + 4) // 8), sharp)


def luma8(data, width, height, tuning, *, stride=None):
    """Process a copy of a single 8-bit Y plane, preserving row padding.

    A 3x3 range-limited binomial filter attenuates noise in flat areas.
    A small residual detail term is scaled down at higher ISO. Borders
    are copied. No frame history, chroma access, file I/O or LUT.
    """
    pitch = width if stride is None else stride
    src = bytes(data)
    if (any(type(v) is not int for v in (width, height, pitch))
            or min(width, height) < 1 or pitch < width or len(src) != pitch * height):
        raise ValueError("Invalid luma plane")
    if tuning is None:
        return src
    if (not isinstance(tuning, NR) or not 1 <= tuning.strength <= 120
            or tuning.sharp8 not in (6, 7, 8)):
        raise ValueError("Invalid NR parameters")
    dst = bytearray(src)
    radius = 4 + tuning.strength // 5
    for y in range(1, height - 1):
        for i in range(y * pitch + 1, y * pitch + width - 1):
            centre = src[i]
            total, weights = 0, 4
            for offset, w in ((-pitch-1, 1), (-pitch, 2), (1-pitch, 1),
                              (-1, 2), (1, 2), (pitch-1, 1), (pitch, 2), (pitch+1, 1)):
                delta = src[i+offset] - centre
                if abs(delta) <= radius:
                    total += w * delta
                    weights += w
            # 1/4 detail addback at stock sharpness. Round symmetrically.
            den = weights * 120 * 32
            step = (abs(total)*tuning.strength*(32-tuning.sharp8) + den//2)//den
            dst[i] = centre + (step if total > 0 else -step)
    return bytes(dst)
