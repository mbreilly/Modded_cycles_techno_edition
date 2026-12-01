#!/usr/bin/env python3
"""Tables d'ATMOS (Modded Cycles, MIT ; notes/99) : atmos_tables.h.
  - relâchement par bloc (DECAY), Q31 : 10 ms .. 30 s, 127 = tenu.
    python3 gen_atmos_tables.py [--check]"""
import pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "atmos_tables.h"
FS = 48000


def q31(x):
    return max(-2 ** 31, min(2 ** 31 - 1, round(x * 2 ** 31)))


def render():
    o = ["/* atmos_tables.h : écrit par gen_atmos_tables.py (ne pas modifier à la main). Modded Cycles, MIT. */",
         "#ifndef ATMOS_TABLES_H", "#define ATMOS_TABLES_H", ""]
    rel = [q31(10 ** (-3 / (0.010 * 3000 ** (d / 126) * FS / 32))) for d in range(127)] + [2 ** 31 - 1]
    o.append("/* relâchement par bloc : DECAY 0..126 = t60 de 10 ms x 3000^(d/126) (10 ms .. 30 s), 127 = tenu */")
    o.append("static const int AT_REL[128] = {")
    for i in range(0, 128, 8):
        o.append("\t" + ", ".join(map(str, rel[i:i + 8])) + ",")
    o.append("};")
    o += ["", "#endif", ""]
    return "\n".join(o)


def main():
    s = render()
    if "--check" in sys.argv:
        ok = OUT.read_text() == s
        print("atmos_tables.h à jour" if ok else "!! atmos_tables.h diffère")
        return 0 if ok else 1
    OUT.write_text(s)
    print(f"écrit {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
