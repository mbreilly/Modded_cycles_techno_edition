#!/usr/bin/env python3
"""Rebuilds every tweak of the Techno Edition from these sources and YOUR official model-cycles_OS1.13.syx, then
(--check) compares them with the ones the patcher uses (../firmware/tweaks/model-cycles_OS1.13/).

    python3 source/rebuild.py --cycles model-cycles_OS1.13.syx --eurorack <clone of pichenettes/eurorack> [--check]

Needs Python 3.8+, the m68k cross toolchain (m68k-linux-gnu-gcc/g++/binutils 13 on Debian/Ubuntu, or m68k-elf-*)
and a clone of https://github.com/pichenettes/eurorack at commit 08460a6 with its stmlib submodule (MACRO is Braids).
The tweaks are written to source/tweaks/model-cycles_OS1.13/ (with the original bytes read from your file: never
share that folder). Mod Settings (mods.c) needs m68k-elf-gcc: with m68k-linux-gnu-gcc it builds, but differs,
and so does Sidechain, which links against it.
"""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
TOOLS = HERE / "tools"
OUT = HERE / "tweaks" / "model-cycles_OS1.13"
REF = HERE.parent / "firmware" / "tweaks" / "model-cycles_OS1.13"
RUNS = [('gen_mod_settings', (), '12-mod-settings.json'), ('gen_sidechain', (), '63-sidechain.json'), ('gen_track_select', (), '64-track-select.json'), ('gen_sc_project', (), '65-sidechain-project.json'), ('gen_machine_click', (), '66-machine-click.json'), ('gen_lfo_polarity', (), '67-lfo-polarity.json'), ('gen_cpu_monitor', (), '61-cpu-monitor.json'), ('gen_midi_dump', (), '68-midi-dump.json'), ('gen_track_filter', ('--soft', '--release'), '48-track-filter-te.json'), ('gen_lfo2', ('--release',), '69-lfo2-te.json'), ('gen_boot_anim', ('--variant', 'te'), '43-boot-anim-te.json'), ('gen_multiline_browser', (), '44-multiline-browser.json'), ('gen_level_pan', (), '46-level-pan-values.json'), ('gen_usb_recover', (), '96-usb-recover.json'), ('gen_machines', ('--own', '--release'), '24-rel-*.json')]
DATA = ['latching-mute', 'trig-preview', 'browser-scroll']
sys.path.insert(0, str(TOOLS))


def hashed(t, ids):
    """the form of ../firmware/tweaks : stock bytes as length + SHA-256, conflicts among these tweaks only"""
    t = json.loads(json.dumps(t))
    for w in t.get("writes", []):
        if "old" in w:
            old = bytes.fromhex(w["old"])
            if old and old.count(0xFF) != len(old) and old.count(0) != len(old):
                w["old_len"], w["old_sha256"] = len(old), hashlib.sha256(old).hexdigest()
                del w["old"]
    if "conflicts" in t:
        t["conflicts"] = [c for c in t["conflicts"] if c in ids]
        if not t["conflicts"]:
            del t["conflicts"]
    return t


def unhash(t, img):
    for w in t["writes"]:
        if "old_sha256" in w:
            b = img[w["off"]:w["off"] + w["old_len"]]
            if hashlib.sha256(b).hexdigest() != w["old_sha256"]:
                raise SystemExit("!! not the official MAIN OS 1.13")
            w["old"] = b.hex()
            del w["old_len"], w["old_sha256"]
    return t


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cycles", required=True, help="the official model-cycles_OS1.13.syx from elektron.se")
    ap.add_argument("--eurorack", required=True, help="clone of pichenettes/eurorack (MACRO)")
    ap.add_argument("--check", action="store_true", help="compare with the tweaks the patcher uses")
    ap.add_argument("--ref", default=str(REF), help=argparse.SUPPRESS)
    args = ap.parse_args()
    import os_file
    img = os_file.main_os_from_syx(args.cycles)
    ref = pathlib.Path(args.ref)
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT / ".shipped").exists():         # test.py had put the patcher's tweaks here
        (OUT / ".shipped").unlink()
    shutil.copy2(ref / "device.json", OUT / "device.json")
    for p in sorted((HERE / "inputs").glob("*.json")):
        (OUT / p.name).write_text(json.dumps(unhash(json.loads(p.read_text(encoding="utf-8")), img), indent=1)
                                  + "\n", encoding="utf-8")
    env = dict(os.environ)
    if "M68K_ELF_CROSS" not in env and not shutil.which("m68k-elf-gcc") and shutil.which("m68k-linux-gnu-gcc"):
        env["M68K_ELF_CROSS"] = "m68k-linux-gnu-"     # no m68k-elf-*: the Debian/Ubuntu cross compiler
    made = []
    for gen, extra, name in RUNS:
        cmd = [sys.executable, str(TOOLS / f"{gen}.py"), "--cycles", str(args.cycles), *extra]
        if gen == "gen_machines":
            cmd += ["--eurorack", args.eurorack]
        print("==", " ".join([gen, *extra]), flush=True)
        subprocess.run(cmd, check=True, cwd=HERE, env=env)
        made += sorted(OUT.glob(name))
    if not args.check:
        return 0
    ids = {json.loads(p.read_text(encoding="utf-8"))["id"] for p in made} | set(DATA)
    bad = 0
    for p in made:
        mine = hashed(json.loads(p.read_text(encoding="utf-8")), ids)
        r = ref / p.name
        theirs = hashed(json.loads(r.read_text(encoding="utf-8")), ids) if r.exists() else None
        same = theirs is not None and all(mine.get(k) == theirs.get(k) for k in ("id", "writes", "symbols", "append"))
        print(f"  {p.name} : {'same' if same else 'DIFFERENT'}")
        bad += not same
    print("all tweaks rebuilt identically" if not bad else f"!! {bad} tweak(s) differ")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
