#!/usr/bin/env python3
"""Tables of the DX machine (Modded Cycles, MIT; notes/82): dx_tables.h (algorithms, patch bank, envelope and level
curves) and dx_names.h (3-letter names of the patches and algorithms, for tools/machines/names/list_names.c).

The 32 algorithms are the DX7's, in the encoding of Mutable Instruments Plaits (plaits/dsp/fm/algorithms.cc,
Copyright 2021 Emilie Gillet, MIT): for each operator from 6 down to 1, where it reads its modulation from (none, bus
1, bus 2, the feedback) and where its output goes (bus 0 = the voice's output, bus 1 or 2), replaced or added, and
whether it is the feedback's source. The patch bank is ours (no Yamaha voice): dark bells, FM basses, clangs, brass
stabs, industrial hits, made for m_reilly's hard industrial techno.
    python3 gen_dx_tables.py
    python3 gen_dx_tables.py --dx7 modded-cycles-dx-bank.syx    # the same bank as a DX7 32-voice .syx (Dexed...)"""
import math, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
FS, BLOCK = 48000.0, 32

# Plaits' opcodes, op 6 first (MIT, see above)
ALGS = """FB | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | ADD(0)
NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | OUTPUT ; FB | OUT(1) ; MOD(1) | ADD(0)
FB | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | ADD(0)
FB_DST | NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; FB_SRC | MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | ADD(0)
FB | OUT(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | ADD(0) ; NO_MOD | OUT(1) ; MOD(1) | ADD(0)
FB_DST | NO_MOD | OUT(1) ; FB_SRC | MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | ADD(0) ; NO_MOD | OUT(1) ; MOD(1) | ADD(0)
FB | OUT(1) ; MOD(1) | OUT(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | ADD(0)
NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; FB | ADD(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | ADD(0)
NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT ; FB | OUT(1) ; MOD(1) | ADD(0)
NO_MOD | OUT(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT ; FB | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | ADD(0)
FB | OUT(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | ADD(0)
NO_MOD | OUT(1) ; NO_MOD | ADD(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT ; FB | OUT(1) ; MOD(1) | ADD(0)
FB | OUT(1) ; NO_MOD | ADD(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | ADD(0)
FB | OUT(1) ; NO_MOD | ADD(1) ; MOD(1) | OUT(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | ADD(0)
NO_MOD | OUT(1) ; NO_MOD | ADD(1) ; MOD(1) | OUT(1) ; MOD(1) | OUTPUT ; FB | OUT(1) ; MOD(1) | ADD(0)
FB | OUT(1) ; MOD(1) | OUT(1) ; NO_MOD | OUT(2) ; MOD(2) | ADD(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT
NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; NO_MOD | OUT(2) ; MOD(2) | ADD(1) ; FB | ADD(1) ; MOD(1) | OUTPUT
NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | OUT(1) ; FB | ADD(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT
FB | OUT(1) ; MOD(1) | OUTPUT ; MOD(1) | ADD(0) ; NO_MOD | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | ADD(0)
NO_MOD | OUT(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT ; FB | OUT(1) ; MOD(1) | ADD(0) ; MOD(1) | ADD(0)
NO_MOD | OUT(1) ; MOD(1) | OUTPUT ; MOD(1) | ADD(0) ; FB | OUT(1) ; MOD(1) | ADD(0) ; MOD(1) | ADD(0)
FB | OUT(1) ; MOD(1) | OUTPUT ; MOD(1) | ADD(0) ; MOD(1) | ADD(0) ; NO_MOD | OUT(1) ; MOD(1) | ADD(0)
FB | OUT(1) ; MOD(1) | OUTPUT ; MOD(1) | ADD(0) ; NO_MOD | OUT(1) ; MOD(1) | ADD(0) ; NO_MOD | ADD(0)
FB | OUT(1) ; MOD(1) | OUTPUT ; MOD(1) | ADD(0) ; MOD(1) | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0)
FB | OUT(1) ; MOD(1) | OUTPUT ; MOD(1) | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0)
FB | OUT(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | ADD(0) ; NO_MOD | ADD(0)
NO_MOD | OUT(1) ; NO_MOD | ADD(1) ; MOD(1) | OUTPUT ; FB | OUT(1) ; MOD(1) | ADD(0) ; NO_MOD | ADD(0)
NO_MOD | OUTPUT ; FB | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | ADD(0) ; NO_MOD | OUT(1) ; MOD(1) | ADD(0)
FB | OUT(1) ; MOD(1) | OUTPUT ; NO_MOD | OUT(1) ; MOD(1) | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0)
NO_MOD | OUTPUT ; FB | OUT(1) ; MOD(1) | OUT(1) ; MOD(1) | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0)
FB | OUT(1) ; MOD(1) | OUTPUT ; NO_MOD | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0)
FB | OUTPUT ; NO_MOD | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0) ; NO_MOD | ADD(0)"""


def opcode(s):
    """-> (src 0..3: none / bus 1 / bus 2 / feedback, dst 0..2, add, fb_src)"""
    src, dst, add, fb = 0, 0, 0, 0
    for t in [x.strip() for x in s.split("|")]:
        if t == "FB":
            src, fb = 3, 1
        elif t == "FB_DST":
            src = 3
        elif t == "FB_SRC":
            fb = 1
        elif t == "NO_MOD":
            pass
        elif t == "OUTPUT":
            dst, add = 0, 1
        elif t.startswith("MOD("):
            src = int(t[4])
        elif t.startswith("OUT("):
            dst, add = int(t[4]), 0
        elif t.startswith("ADD("):
            dst, add = int(t[4]), 1
        else:
            raise SystemExit(f"!! opcode {t}")
    return src, dst, add, fb


# --- the bank (ours) ---------------------------------------------------------------------------------------------
# op: (ratio, level 0..99, (R1, R2, R3, R4), (L1, L2, L3, L4), detune cents, velocity sensitivity 0..7)
PERC = ((99, 45, 35, 40), (99, 60, 0, 0))
HIT = ((99, 55, 45, 60), (99, 60, 0, 0))
CLICK = ((99, 85, 60, 70), (99, 0, 0, 0))
SUS = ((80, 30, 40, 45), (99, 90, 85, 0))
BASS = ((99, 50, 40, 60), (99, 75, 60, 0))
SLOW = ((55, 25, 30, 25), (99, 95, 90, 0))
BRASS = ((60, 45, 40, 55), (99, 88, 80, 0))
LONG = ((99, 25, 22, 30), (99, 70, 0, 0))


def op(ratio, level, env=PERC, det=0, vs=2):
    return (ratio, level, env[0], env[1], det, vs)


C = lambda r=1.0, l=99, env=PERC, det=0: op(r, l, env, det, 0)        # noqa: E731  carrier
M = lambda r, l, env=PERC, det=0, vs=3: op(r, l, env, det, vs)        # noqa: E731  modulator

# (name, algorithm 1..32, feedback 0..7, ops 1..6)
BANK = [
    ("BEL", 5, 2, [C(1, 99, LONG), M(3.5, 72, LONG), C(2, 85, LONG, 3), M(5.19, 68, LONG), C(0.5, 80, LONG), M(1.41, 60, LONG)]),
    ("TUB", 5, 0, [C(1, 99, LONG), M(3.5, 78, PERC), C(1, 90, LONG, -4), M(3.5, 74, PERC, 5), C(2.76, 70, LONG), M(5.4, 60, PERC)]),
    ("GNG", 1, 3, [C(1, 99, LONG), M(1.41, 82, LONG), C(0.5, 80, LONG), M(2.76, 78, LONG), M(1.73, 74, LONG), M(4.12, 70, LONG)]),
    ("ANV", 7, 4, [C(1, 99, HIT), M(2.76, 85, HIT), C(1.41, 85, HIT), M(5.4, 80, CLICK), M(8.93, 70, CLICK), M(3.17, 76, HIT)]),
    ("CLG", 4, 5, [C(1, 99, HIT), M(1.41, 84, HIT), C(2.76, 90, HIT), M(3.73, 80, HIT), M(1.06, 82, HIT), M(7.13, 70, CLICK)]),
    ("PIP", 3, 1, [C(1, 99, PERC), M(3, 76, PERC), M(5, 60, PERC), C(1, 88, PERC, 6), M(3, 74, PERC), M(7, 58, PERC)]),
    ("SHD", 29, 6, [C(2.76, 92, HIT), C(5.4, 80, HIT), C(4.12, 84, HIT), M(9.6, 90, HIT), C(1.41, 85, PERC), M(13.3, 90, HIT)]),
    ("CHN", 25, 7, [C(1.41, 90, CLICK), C(3.17, 86, CLICK), C(5.4, 80, CLICK), C(7.13, 78, CLICK), M(11.1, 88, CLICK), M(2.0, 80, HIT)]),
    ("BAS", 5, 4, [C(0.5, 99, BASS), M(0.5, 80, BASS), C(1, 80, BASS), M(1, 70, BASS), C(0.5, 70, BASS, 4), M(1.5, 62, BASS)]),
    ("SUB", 1, 0, [C(0.5, 99, BASS), M(0.5, 62, BASS), C(1, 40, BASS), M(1, 50, BASS), M(1, 40, BASS), M(2, 30, BASS)]),
    ("RBS", 1, 2, [C(0.5, 99, BASS), M(1, 78, PERC), M(0.5, 72, BASS), M(1, 66, PERC), M(2, 60, CLICK), M(1, 70, BASS)]),
    ("GRW", 2, 6, [C(0.5, 99, BASS), M(0.5, 84, BASS), M(1, 76, BASS), M(1.5, 70, BASS), M(0.5, 80, BASS), M(1, 60, BASS)]),
    ("SAW", 32, 7, [C(1, 70, SUS, 7), C(1, 40, SUS, -7), C(2, 30, SUS), C(0.5, 60, SUS), C(1, 30, SUS, 3), C(1, 99, SUS)]),
    ("SQR", 5, 0, [C(1, 99, SUS), M(2, 80, SUS), C(0.5, 70, SUS), M(1, 70, SUS), C(3, 40, SUS), M(1, 60, SUS)]),
    ("BRS", 22, 5, [C(1, 99, BRASS), C(1, 90, BRASS, 5), C(1, 88, BRASS, -5), M(1, 82, BRASS), C(2, 70, BRASS), M(1, 88, BRASS)]),
    ("STB", 22, 6, [C(1, 99, HIT), C(1, 92, HIT, 7), C(0.5, 90, HIT, -7), M(1, 86, HIT), C(2, 80, HIT), M(2, 84, HIT)]),
    ("HRN", 18, 4, [C(1, 99, BRASS), M(1, 70, BRASS), M(2, 66, BRASS), M(1, 72, BRASS), M(3, 60, BRASS), M(1, 70, BRASS)]),
    ("ORG", 32, 2, [C(0.5, 99, SUS), C(1, 88, SUS), C(1.5, 70, SUS), C(2, 76, SUS), C(3, 60, SUS), C(4, 58, SUS)]),
    ("PAD", 6, 3, [C(1, 99, SLOW), M(1, 66, SLOW, 5), C(2, 84, SLOW, -5), M(2, 60, SLOW), C(0.5, 88, SLOW), M(3, 62, SLOW)]),
    ("DRN", 2, 5, [C(0.5, 99, SLOW), M(0.5, 76, SLOW), M(1.01, 74, SLOW), M(2.02, 66, SLOW), M(0.5, 78, SLOW), M(1.5, 60, SLOW)]),
    ("HIT", 16, 7, [C(1, 99, HIT), M(1.41, 86, HIT), M(3.73, 80, CLICK), M(2.76, 82, HIT), M(6.3, 74, CLICK), M(9.1, 80, CLICK)]),
    ("KIK", 1, 0, [C(0.5, 99, PERC), M(0.5, 90, CLICK), M(1, 70, CLICK), M(3, 60, CLICK), M(1, 50, CLICK), M(7, 66, CLICK)]),
    ("SNR", 5, 7, [C(1, 99, HIT), M(1.41, 80, HIT), C(3.17, 80, CLICK), M(7.13, 90, CLICK), C(2.1, 70, HIT), M(11.3, 88, CLICK)]),
    ("HAT", 31, 7, [C(5.4, 92, CLICK), C(8.93, 86, CLICK), C(12.3, 80, CLICK), C(15.1, 76, CLICK), M(19.7, 90, CLICK), M(27.3, 90, CLICK)]),
    ("CYM", 29, 7, [C(3.17, 95, LONG), M(7.13, 92, LONG), C(5.4, 90, LONG), M(11.1, 90, LONG), C(8.93, 80, LONG), M(15.6, 88, LONG)]),
    ("TOM", 5, 1, [C(0.5, 99, PERC), M(0.5, 80, CLICK), C(1, 80, PERC), M(1.5, 70, CLICK), C(0.75, 60, PERC), M(2.76, 60, CLICK)]),
    ("ZAP", 1, 6, [C(1, 99, CLICK), M(4, 90, CLICK), M(8, 80, CLICK), M(1, 80, CLICK), M(2, 70, CLICK), M(16, 70, CLICK)]),
    ("SIR", 19, 3, [C(1, 99, SUS), M(1.007, 84, SUS), M(0.5, 70, SUS), C(1.5, 90, SUS), C(2, 70, SUS), M(1, 80, SUS)]),
    ("NOI", 31, 7, [C(1, 70, LONG), C(1.41, 60, LONG), C(2.76, 60, LONG), C(5.4, 60, LONG), M(1.06, 99, LONG), M(17.3, 99, LONG)]),
    ("SCR", 7, 6, [C(1, 99, SLOW), M(13.3, 80, SLOW), C(1.41, 80, SLOW), M(9.6, 86, SLOW), M(17.1, 70, SLOW), M(2.76, 84, SLOW)]),
    ("BLD", 1, 7, [C(1, 99, SUS), M(1, 90, SUS), M(2, 84, SUS), M(1, 80, SUS), M(3, 72, SUS), M(1, 86, SUS)]),
    ("VOX", 21, 2, [C(1, 99, SLOW), C(3, 66, SLOW, 4), M(1, 70, SLOW), C(5, 56, SLOW), C(7, 50, SLOW, -4), M(1, 60, SLOW)]),
]


def att_of(level):
    """DX level 0..99 -> attenuation, log2 units << 16 (0.75 dB per step; 0 = full)"""
    return int(round((99 - level) * 0.75 / 6.0206 * 65536))


def speed_of(rate):
    """DX rate 0..99 -> envelope speed, log2 units << 16 per block (full 96 dB in 30 s x 2^(-rate / 7.5))"""
    t = 30.0 * 2 ** (-rate / 7.5)
    return max(1, int(round(16 * 65536 / (t * FS / BLOCK))))


def main():
    algs = [[opcode(s.strip()) for s in line.split(";")] for line in ALGS.splitlines()]
    assert len(algs) == 32 and all(len(a) == 6 for a in algs)
    out = ["/* generated by gen_dx_tables.py: do not edit (notes/82) */", "#ifndef DX_TABLES_H", "#define DX_TABLES_H", "",
           "/* algorithms (DX7, encoding of Plaits, MIT): per op 6..1, bits 0-1 source (0 none, 1 bus 1, 2 bus 2,",
           " * 3 feedback), 2-3 destination (0 output, 1, 2), 4 add, 5 feedback source */",
           "static const unsigned char DX_ALG[32][6] = {"]
    for a in algs:
        out.append("\t{ " + ", ".join(str(s | (d << 2) | (ad << 4) | (fb << 5)) for s, d, ad, fb in a) + " },")
    out.append("};")
    assert len(BANK) == 32 and len({n for n, *_ in BANK}) == 32
    out += ["", "/* patch: algorithm 0..31, feedback 0..7; per op 1..6: pitch (semitones << 16), attenuation of its level",
            " * (log2 << 16), velocity sensitivity 0..7, envelope speeds R1..R4 (log2 << 16 per block) and attenuations",
            " * L1..L4 (log2 << 16) */",
            "struct dx_op { s32 pitch, att; s32 rate[4], lev[4]; s32 vs; };",
            "struct dx_patch { s32 alg, fb; struct dx_op op[6]; };",
            "static const struct dx_patch DX_BANK[32] = {"]
    for name, alg, fb, ops in BANK:
        assert len(ops) == 6 and 1 <= alg <= 32 and 0 <= fb <= 7
        rows = []
        for ratio, level, rates, levels, det, vs in ops:
            pitch = int(round((12 * math.log2(ratio) + det / 100) * 65536))
            rows.append("{ %d, %d, { %s }, { %s }, %d }" % (pitch, att_of(level), ", ".join(str(speed_of(r)) for r in rates),
                                                          ", ".join(str(att_of(l)) for l in levels), vs))
        out.append(f"\t{{ {alg - 1}, {fb}, {{ /* {name} */\n\t\t" + ",\n\t\t".join(rows) + " } },")
    out.append("};")
    # 2^-f, f = j / 64 (Q31), for the level curve
    out.append("static const s32 DX_EXP2[65] = { " + ", ".join(str(min(0x7fffffff, int(round(2 ** (-j / 64) * 2 ** 31))))
                                                    for j in range(65)) + " };")
    # sine, 1024 points, Q15, read without interpolation (phase >> 22)
    sin = [max(-32767, min(32767, int(round(32767 * math.sin(2 * math.pi * i / 1024))))) for i in range(1024)]
    out.append("static const s16 DX_SIN[1024] = {\n\t" + ",\n\t".join(", ".join(str(v) for v in sin[i:i + 16])
                                                                     for i in range(0, 1024, 16)) + "\n};")
    out += ["#endif", ""]
    (HERE / "dx_tables.h").write_text("\n".join(out))
    names = ["/* generated by gen_dx_tables.py: do not edit (notes/82) */",
             "static const char ndx[32][4] = { " + ", ".join(f'"{n}"' for n, *_ in BANK) + " };",
             "static const char nda[33][4] = { \"PAT\", " + ", ".join(f'"A{i}"' for i in range(1, 33)) + " };", ""]
    (HERE / "dx_names.h").write_text("\n".join(names))


def dx7_ratio(ratio):
    """ratio -> (coarse 0..31, fine 0..99) of the DX7 closest in log"""
    best = None
    for c in range(32):
        for f in range(100):
            r = (0.5 if c == 0 else c) * (1 + f / 100)
            e = abs(math.log(r / ratio))
            if best is None or e < best[0]:
                best = (e, c, f)
    return best[1], best[2]


def dx7_syx():
    """The bank as a DX7 32-voice bulk dump (VMEM, 4104 bytes), for editing in a DX7 editor such as Dexed; the parts
    the DX machine does not have are left neutral (no scaling, no LFO, flat pitch envelope, transpose C3)."""
    data = bytearray()
    for name, alg, fb, ops in BANK:
        v = bytearray(128)
        for k, (ratio, level, rates, levels, det, vs) in enumerate(ops):
            o = (5 - k) * 17                         # operator 6 first
            c, f = dx7_ratio(ratio)
            v[o:o + 4], v[o + 4:o + 8] = bytes(rates), bytes(levels)
            v[o + 8] = 39                            # break point C3, no level scaling
            v[o + 12] = (max(0, min(14, det + 7)) << 3)
            v[o + 13] = vs << 2
            v[o + 14] = level
            v[o + 15], v[o + 16] = c << 1, f
        v[102:106], v[106:110] = bytes([99] * 4), bytes([50] * 4)
        v[110], v[111] = alg - 1, (1 << 3) | fb      # oscillator key sync on, as the DX machine
        v[112], v[116], v[117] = 35, 1, 24
        v[118:128] = name.ljust(10).encode("ascii")
        data += v
    return bytes([0xF0, 0x43, 0x00, 0x09, 0x20, 0x00]) + bytes(data) + bytes([(-sum(data)) & 0x7F, 0xF7])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--dx7"]:
        pathlib.Path(sys.argv[2]).write_bytes(dx7_syx())
    else:
        main()
