#!/usr/bin/env python3
"""Runs the emulator tests of the Techno Edition: the Model:Cycles' own code (from YOUR official OS 1.13 file) runs
in Unicorn, an m68k/ColdFire CPU emulator, with and without each mod, and every test checks that the mod does what it
should and leaves the rest of the OS alone.

    python3 source/test.py --cycles model-cycles_OS1.13.syx            # every test
    python3 source/test.py --cycles model-cycles_OS1.13.syx level_pan   # only the tests whose name contains this
    python3 source/test.py --list

Needs Python 3.8+ and `pip install -r source/requirements-dev.txt` (Unicorn, NumPy). Five tests also need the m68k objdump (binutils-m68k-linux-gnu
on Debian/Ubuntu, or the m68k-elf binutils) to decode the CPU's EMAC instructions, and dx_bank a C compiler (cc); without
them those tests are skipped, and said so.

The tests read the tweaks in source/tweaks/model-cycles_OS1.13/: the ones you rebuilt from these sources with
rebuild.py, or, if that folder is empty (or with --shipped), the tweaks the patcher uses (../firmware/tweaks/),
completed with the original bytes read from your file. Never share that folder: it holds Elektron's bytes.
Each test prints what it checks (in French: the project's notes are in French) and ends with its verdict.
"""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
TWEAKS = HERE / "tweaks" / "model-cycles_OS1.13"
SHIPPED = pathlib.Path(os.environ.get("MC_REPO", HERE.parent)) / "firmware" / "tweaks" / "model-cycles_OS1.13"
STOCK_SYX_SHA256 = '44fe586269631a0ca7da25a3383fc6733c314809505fc3cc52f1e0ed9800640c'
TE = ['latching-mute', 'trig-preview', 'browser-scroll', 'mod-settings', 'rel-macro-acid-t9-t8-ubsaw-606-909-smp-gran-wave-rumbl-vacf-metl2-xmod-dx-growl-atmos-empty-bias-707-midi', 'boot-anim-te', 'multiline-browser', 'level-pan-values', 'track-filter-te', 'cpu-monitor', 'sidechain', 'track-select', 'sidechain-project', 'machine-click', 'lfo-polarity', 'midi-dump', 'lfo2-te', 'usb-recover']
TESTS = [('test_boot_anim', ('--variant', 'te'), "Boot animation: the OS's own animation task draws every frame and the version, and hands over as stock"), ('test_trig_preview', ('--with', 'TE'), 'Trig preview (hold a trig + PAGE) also plays while the sequencer is paused by a MIDI Stop'), ('test_multiline_browser', (), "Multi-line browser: the OS's real file browser draws long names on several lines"), ('test_level_pan', (), 'LEVEL and pan shown as numbers on the main screen, pixel for pixel, for 3 s'), ('test_track_filter', ('--release', '--quick', '--only', 'knob,display,table,save,plock,attack_ui,law'), 'Per-track filter: its response law, knob, screen, machine table, saving and p-locks'), ('test_cpu_monitor', (), "CPU monitor: the load measured from the OS's own audio task, its screen and its LED"), ('test_sidechain', ('--menu-only',), "Sidechain: its menu, its record in the project and the OS's audio path left alone"), ('test_track_select', (), 'Trk Trig: the track buttons select a track without playing it'), ('test_sc_project', ('--with', 'TE'), 'The sidechain settings are saved and loaded with the project'), ('test_lfo_polarity', (), "LFO polarity (BI/UNI): the OS's LFOs, exact EMAC maths, and the LFO Setup menu"), ('test_midi_dump', (), 'GET for the plug-in: the Cycles sends its sound back over MIDI from the real project'), ('test_lfo2', ('--release', '--with', 'TE<lfo2-te'), 'LFO 2 on every track, on top of the whole firmware'), ('test_arpx_nrpn', ('--machines', '24-rel-*.json', '--with', 'TE-rel-'), "The arpeggiator's NRPNs for the plug-in, through the real MIDI input"), ('test_usb_rx', (), '6-channel USB audio: the receive path (computer to Cycles) under a modelled USB controller'), ('test_dx_bank', ('--release', 'REPO'), 'DX7 banks (patch.py --dx-bank): each voice in the firmware plays as the bank says (needs a C compiler)')]
NEEDS = {'test_track_filter': ('m68k objdump',), 'test_lfo_polarity': ('m68k objdump',), 'test_lfo2': ('m68k objdump',), 'test_cpu_monitor': ('m68k objdump',), 'test_dx_bank': ('m68k objdump', 'cc')}           # besides Unicorn: m68k objdump (binutils) to decode the EMAC, a C compiler for references


def te_arg(a):
    """TE: --with every tweak of the Techno Edition; TE<id: those before id (the test adds its own); TE-id: all but
    id; REPO: this repository (MC_REPO)"""
    if a == "TE":
        return ",".join(TE)
    if a.startswith("TE<"):
        return ",".join(TE[:TE.index(a[3:])])
    if a.startswith("TE-"):
        return ",".join(i for i in TE if not i.startswith(a[3:]))
    if a == "REPO":
        return os.environ.get("MC_REPO", str(HERE.parent))
    return a


def unhash(tweaks, img):
    """old_len + old_sha256 -> old: the bytes of your file under each write, the tweaks applied in the patcher's
    order (a write can change bytes an earlier mod wrote)"""
    data = bytearray(img)
    for t in sorted(tweaks, key=lambda t: t.get("order", 0)):
        for w in t.get("writes", []):
            off = w["off"]
            if "old_sha256" in w:
                n = w["old_len"]
                for b in (bytes(data[off:off + n]), img[off:off + n]):
                    if hashlib.sha256(b).hexdigest() == w["old_sha256"]:
                        break
                else:
                    raise SystemExit(f"!! {t['id']}: not the official MAIN OS 1.13")
                w["old"] = b.hex()
                del w["old_len"], w["old_sha256"]
            new = bytes.fromhex(w["new"])
            data[off:off + len(new)] = new
    return tweaks


def shipped(img, missing_only=False):
    """the patcher's tweaks into TWEAKS, with the original bytes from your file (missing_only: those rebuild.py does
    not make: drumkilla's latching-mute, trig-preview and browser-scroll)"""
    TWEAKS.mkdir(parents=True, exist_ok=True)
    files = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(SHIPPED.glob("*.json"))}
    files.update({p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted((HERE / "inputs").glob("*.json"))})
    unhash([t for n, t in files.items() if n != "device.json"], img)
    for name, t in files.items():
        if missing_only and (TWEAKS / name).exists():
            continue
        if name != "device.json":
            t.setdefault("conflicts", [])           # the patcher's tweaks drop an empty list
        if not missing_only:
            (TWEAKS / ".shipped").write_text("written by test.py from ../firmware/tweaks; rebuild.py removes it\n")
        (TWEAKS / name).write_text(json.dumps(t, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="only the tests whose name contains one of these")
    ap.add_argument("--cycles", help="the official model-cycles_OS1.13.syx from elektron.se")
    ap.add_argument("--shipped", action="store_true", help="test the patcher's tweaks, even if you rebuilt yours")
    ap.add_argument("--list", action="store_true", help="list the tests and what they prove")
    args = ap.parse_args()
    tests = [t for t in TESTS if not args.names or any(n in t[0] for n in args.names)]
    if args.list:
        for name, extra, what in tests:
            print(f"{name[5:]:<20} {what}")
        return 0
    if not args.cycles:
        ap.error("give the official model-cycles_OS1.13.syx with --cycles")
    syx = pathlib.Path(args.cycles).expanduser().resolve()
    if hashlib.sha256(syx.read_bytes()).hexdigest() != STOCK_SYX_SHA256:
        raise SystemExit(f"!! {syx.name} is not the official model-cycles_OS1.13.syx (SHA-256 {STOCK_SYX_SHA256[:16]}...)")
    try:
        import unicorn, numpy  # noqa: F401
    except ImportError:
        raise SystemExit("!! the tests need Unicorn and NumPy: pip install -r source/requirements-dev.txt")
    sys.path.insert(0, str(HERE / "tools"))
    import os_file
    img = os_file.main_os_from_syx(str(syx))
    if args.shipped or not any(TWEAKS.glob("[0-9]*.json")) or (TWEAKS / ".shipped").exists():
        if not SHIPPED.is_dir():
            raise SystemExit("!! no tweaks: run rebuild.py first, or keep this folder next to ../firmware/")
        shipped(img)
        print(f"tweaks: the patcher's (firmware/tweaks/), original bytes from {syx.name}")
    else:
        if SHIPPED.is_dir():
            shipped(img, missing_only=True)
        print(f"tweaks: yours ({TWEAKS.relative_to(HERE.parent)}, from rebuild.py; --shipped for the patcher's)")
    failed = []
    cross = os.environ.get("M68K_CROSS")
    objdump = shutil.which(f"{cross}objdump") if cross else \
        shutil.which("m68k-linux-gnu-objdump") or shutil.which("m68k-elf-objdump")
    cc = shutil.which("cc")
    skipped = []
    for name, extra, what in tests:
        need = [n for n, ok in (("m68k objdump", objdump), ("cc", cc)) if n in NEEDS.get(name, ()) and not ok]
        if need:
            print(f"skip {name[5:]:<20}        needs {' and '.join(need)} (see source/README.md)")
            skipped.append(name)
            continue
        cmd = [sys.executable, str(HERE / "tools" / "emu" / f"{name}.py"), "--cycles", str(syx),
               *[te_arg(a) for a in extra]]
        t0 = time.time()
        r = subprocess.run(cmd, cwd=HERE, text=True, capture_output=True, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        ok = r.returncode == 0
        print(f"{'ok  ' if ok else 'FAIL'} {name[5:]:<20} {time.time() - t0:5.0f} s  {what}", flush=True)
        if not ok:
            failed.append(name)
            print("     " + "\n     ".join((r.stdout + r.stderr).strip().splitlines()[-25:]))
    print(f"{len(tests) - len(failed) - len(skipped)} of {len(tests)} tests passed"
          + (f"; SKIPPED (missing tools): {', '.join(skipped)}" if skipped else "")
          + (f"; FAILED: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
