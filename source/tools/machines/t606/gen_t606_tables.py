#!/usr/bin/env python3
"""Tables of the 606 machine (tools/machines/t606/t606_tables.h). Written for Modded Cycles (MIT, see LICENSE).
Every value that needs float maths is computed here once; the ColdFire only does integer maths.

  exp2_frac[j] = 2^(j/64) in Q16, j = 0..64
  svf_g[s]     = tan(pi f / 48000) in Q15, f = 125 Hz * 2^(s/18), s = 0..SVF_N-1 (125 Hz .. 14.1 kHz)
  sine[i]      = sin(2 pi i / 256) in Q15, i = 0..256 (linear interpolation)
  metal_inc[i] = phase increments of the six square oscillators of the TR-606 metal section,
                 245 / 306 / 365 / 415 / 437 / 619 Hz (the commonly quoted values of the 606 hi-hat / cymbal source)
  m909_inc[i]  = the six squares of the 909-style metal voices (9CH, 9OH, 9RD, 9CR, 28/10/2026): our own set,
                 300 Hz x 1, 1.342, 1.617, 1.893, 2.276, 2.791 (inharmonic, higher and wider than the 606's),
                 increments at 32 kHz (those voices compute their metal at 32 kHz)
  drum[v]      = the four tonal voices (BD, SD, LT, HT): physical values below, converted to integers.
"""
import math
import pathlib
import sys

FS = 48000
SVF_N = 124
METAL = (245.0, 306.0, 365.0, 415.0, 437.0, 619.0)
M909 = tuple(300.0 * r for r in (1.0, 1.342, 1.617, 1.893, 2.276, 2.791))
INC = 2 ** 32 / FS


def svf_index(f):
    return round(18 * math.log2(f / 125))


def tau(sec):                  # time constant in samples
    return max(2, round(sec * FS))


def t60(sec):                  # T60 -> time constant in samples
    return tau(sec / 6.9078)


def phase(rad):
    return round((rad % (2 * math.pi)) / (2 * math.pi) * 2 ** 32) & 0xffffffff


# Tonal voices, after the published TR-606 recordings analysis (settled pitch, glide, T60s) and the circuit
# description: a tuned sine "shell" with a pitch glide, a short strike sine, a rise that softens the start, and
# filtered noise (BD click, SD snappy wires, tom stick noise).
#   f       settled frequency of the main sine (Hz)        glide   extra pitch at the trig at SWEEP 64 (x f)
#   gtau    glide time constant (s)                        ph      start phase (rad)
#   la, ta  main level, T60 (s)                            la2,ta2 second level on the same sine (SD transient)
#   rise    rise time constant (s)                         fb, phb, lb, tb: strike sine (Hz, rad, level, T60 s)
#   nf, nq  noise filter frequency (Hz), Q                 nmode   0 low-pass x 2, 1 band-pass, 2 band + 0.3 high-pass
#   ln, tn  noise level (at CONTOUR 64), T60 (s)           tnf     noise attack (s, 0: none)
#   dmask   1: DECAY scales the main sine, 2: DECAY scales the noise
#   gain    output gain (x)                                ls      saw level in the main sine (harmonics)
#   ng      noise gain (default 1)
# levels are stored at half scale (headroom for the accent and the strike), the gain at twice its value.
DRUMS = [
    dict(name="BD", f=57.5, glide=1.28, gtau=0.012, ph=-0.33 * math.pi, la=0.92, ta=0.62, la2=0, ta2=0.01,
         rise=0.0003, fb=0, phb=0, lb=0, tb=0.01, nf=3000, nq=0.707, nmode=0, ln=1.0, tn=0.030, tnf=0,
         dmask=1, gain=1.0, ls=0.015),
    dict(name="SD", f=201.1, glide=0.742, gtau=0.0133, ph=1.171, la=0.10, ta=0.15, la2=0.11, ta2=0.030,
         rise=0.00025, fb=0, phb=0, lb=0, tb=0.01, nf=3000, nq=1.28, nmode=2, ln=1.0, tn=0.26, tnf=0.0012,
         dmask=3, gain=1.0, ng=1.6),
    dict(name="LT", f=124.4, glide=0.32, gtau=0.0506, ph=2.283, la=0.80, ta=0.50, la2=0, ta2=0.01,
         rise=0.00012, fb=367.0, phb=0.2, lb=0.84, tb=0.005, nf=2500, nq=0.7, nmode=1, ln=1.0, tn=0.040, tnf=0,
         dmask=1, gain=1.0, ls=0.035),
    dict(name="HT", f=208.0, glide=0.10, gtau=0.030, ph=2.674, la=0.80, ta=0.37, la2=0, ta2=0.01,
         rise=0.00012, fb=285.0, phb=0.42, lb=0.57, tb=0.0125, nf=2000, nq=0.7, nmode=1, ln=1.0, tn=0.040, tnf=0,
         dmask=1, gain=1.0, ls=0.03),
]
# 30/10/2026, against m_reilly's TR-606 recordings (wadm "warm" kit, notes/89 §11): ls = saw mixed into the main sine
# (harmonics -40 dB like the recordings, the shells were pure sines), the BD click at 3 kHz and 30 ms (was 1.4 kHz,
# 20 ms), the SD snappy x 1.6 (ng) over a shell / 2.8 and shorter (ta 0.243, tn 0.395), the toms longer (ta 0.328 /
# 0.218) with brighter stick noise (900 / 1200 Hz, HT level 0.8).
# output gains, found by test_t606.py so that the defaults (PUNCH off) peak near -3 dBFS
GAINS = {"BD": 1.07, "SD": 3.4, "LT": 1.15, "HT": 1.10}


def q15(x):
    return max(0, min(32767, round(x * 32768)))


def drum_row(d):
    k = 1 / d["nq"]
    if d["nmode"] == 0:
        a, b, c = 0.0, 1.99, 0.0              # the BD click: low-pass x 2
    elif d["nmode"] == 1:
        a, b, c = k, 0.0, 0.0
    else:                                   # k bp + 0.3 hp, hp = x - k bp - lp
        a, b, c = 0.7 * k, -0.3, 0.3
    ng = d.get("ng", 1.0)                   # noise gain (the SD's snappy, 30/10/2026)
    q30 = lambda x: round(x * ng * 2 ** 30)
    g = GAINS[d["name"]] * d["gain"]
    vals = [
        round(d["f"] * INC), round(d["glide"] * 4096), tau(d["gtau"]), phase(d["ph"]),
        q15(d["la"] / 2), t60(d["ta"]), q15(d["la2"] / 2), t60(d["ta2"]), tau(d["rise"]),
        round(d["fb"] * INC), phase(d["phb"]), q15(d["lb"] / 2), t60(d["tb"]),
        svf_index(d["nf"]), round(k * 32768), q30(a), q30(b), q30(c),
        q15(d["ln"]), t60(d["tn"]), tau(d["tnf"]) if d["tnf"] else 0, d["dmask"], round(g * 8192), q15(d.get("ls", 0)),
    ]
    return "\t{" + ", ".join(str(v) for v in vals) + "},\t/* " + d["name"] + " */"


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).with_name("t606_tables.h"))
    e = [round(65536 * 2 ** (j / 64)) for j in range(65)]
    g = [round(32768 * math.tan(math.pi * 125 * 2 ** (s / 18) / FS)) for s in range(SVF_N)]
    sn = [round(32767 * math.sin(2 * math.pi * i / 256)) for i in range(257)]
    inc = [round(f * INC) for f in METAL]
    inc9 = [round(f * 2 ** 32 / 32000) for f in M909]
    assert max(g) < 65536
    lines = [
        "/* Generated by gen_t606_tables.py: do not edit. */",
        "#ifndef T606_TABLES_H",
        "#define T606_TABLES_H",
        "#include <stdint.h>",
        f"#define SVF_N {SVF_N}",
        "static const uint32_t exp2_frac[65] = {" + ", ".join(map(str, e)) + "};",
        "static const uint16_t svf_g[SVF_N] = {" + ", ".join(map(str, g)) + "};",
        "static const int16_t sine_t[257] = {" + ", ".join(map(str, sn)) + "};",
        "static const uint32_t metal_inc[6] = {" + ", ".join(f"{x}u" for x in inc) + "};",
        "static const uint32_t m909_inc[6] = {" + ", ".join(f"{x}u" for x in inc9) + "};",
        "struct dspec {",
        "\tuint32_t inc; uint16_t glide, gtau; uint32_t ph;",
        "\tuint16_t la, ta, la2, ta2, rise;",
        "\tuint32_t incb, phb; uint16_t lb, tb;",
        "\tuint16_t nf, nk; int32_t na, nb, nc;",
        "\tuint16_t ln, tn, tnf, dmask, gain, ls;",
        "};",
        "static const struct dspec drum_spec[4] = {",
        *[drum_row(d) for d in DRUMS],
        "};",
        "#endif",
        "",
    ]
    out.write_text("\n".join(lines))


if __name__ == "__main__":
    main()
