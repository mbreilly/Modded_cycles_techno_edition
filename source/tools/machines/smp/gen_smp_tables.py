#!/usr/bin/env python3
"""Tables de SMP, GRAN et WAVE (tools/machines/smp/) -> smp_tables.h : 2^(k/12) et 2^(j/768) en Q30 ; pour GRAN, la
longueur des grains, la demi-fenêtre de Hann et le gain des grains superposés.

    python3 tools/machines/smp/gen_smp_tables.py [--check]
"""
import math
import pathlib
import sys

OUT = pathlib.Path(__file__).resolve().parent / "smp_tables.h"


def text():
    note = [round(2 ** (k / 12) * 2 ** 30) for k in range(12)]
    frac = [round(2 ** (j / 768) * 2 ** 30) for j in range(65)]
    out = ["/* Généré par gen_smp_tables.py : ne pas modifier. */",
           "/* SMP_NOTE[k] = 2^(k/12), SMP_FRAC[j] = 2^(j/768) (1/64 de demi-ton), Q30 */",
           "static const s32 SMP_NOTE[12] = {"]
    out += ["\t" + ", ".join(str(x) for x in note[i:i + 6]) + "," for i in range(0, 12, 6)]
    out += ["};", "static const s32 SMP_FRAC[65] = {"]
    out += ["\t" + ", ".join(str(x) for x in frac[i:i + 6]) + "," for i in range(0, 65, 6)]
    out += ["};"]
    # GRAN : longueur des grains (SHAPE 0..127 -> 240 .. 24 000 échantillons, 5 ms .. 500 ms, exponentielle),
    # demi-fenêtre de Hann (65 points, Q15), gain pour k grains superposés (1 / racine de k, Q15)
    glen = [round(240 * 100 ** (k / 127)) for k in range(128)]
    hann = [min(32767, round(32768 * (0.5 - 0.5 * math.cos(math.pi * j / 64)))) for j in range(65)]
    gain = [round(32767 / math.sqrt(max(k, 1))) for k in range(9)]
    out += ["#ifdef GRAN_TABLES", "/* GRAN_LEN[k] = 240 x 100^(k/127) échantillons ; GRAN_HANN[j] = (1 - cos(pi j / 64)) / 2, Q15 ;",
            " * GRAN_GAIN[k] = 1 / racine(k), Q15 */", "static const s32 GRAN_LEN[128] = {"]
    out += ["\t" + ", ".join(str(x) for x in glen[i:i + 12]) + "," for i in range(0, 128, 12)]
    out += ["};", "static const s32 GRAN_HANN[65] = {"]
    out += ["\t" + ", ".join(str(x) for x in hann[i:i + 12]) + "," for i in range(0, 65, 12)]
    out += ["};", "static const s32 GRAN_GAIN[9] = { " + ", ".join(str(x) for x in gain) + " };", "#endif", ""]
    return "\n".join(out)


if __name__ == "__main__":
    t = text()
    if "--check" in sys.argv:
        sys.exit(0 if OUT.read_text() == t else "!! smp_tables.h n'est pas à jour")
    OUT.write_text(t)
