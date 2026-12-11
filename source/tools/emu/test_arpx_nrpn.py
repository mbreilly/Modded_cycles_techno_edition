import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import contextlib
import io
import json
import pathlib
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import gen_midi_dump as G
import test_midi_dump as D
import os_file as T
DEV = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13'
MODS = 'browser-scroll,trig-preview,boot-anim-mfc,multiline-browser,level-pan-values,mod-settings,cpu-monitor,track-filter-soft,usb-recover,lfo-polarity,sidechain,track-select,sidechain-project,machine-click,midi-dump'
FAIL = []

def check(ok, msg):
    print(f"  {('ok   ' if ok else 'ECHEC')} {msg}", flush=True)
    if not ok:
        FAIL.append(msg)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default=MODS)
    ap.add_argument('--machines', default='24-own-*.json')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in DEV.glob('[0-9]*.json')}
    load = lambda i: json.loads(files[i].read_text(encoding='utf-8'))
    own = json.loads(sorted(DEV.glob(args.machines))[-1].read_text(encoding='utf-8'))
    ids = list(dict.fromkeys([i for i in args.others.split(',') if i] + list(G.NEEDS) + ['midi-dump']))
    full = sorted([own] + [load(i) for i in ids], key=lambda t: t['order'])
    with contextlib.redirect_stdout(io.StringIO()):
        build.check_conflicts(full)
        pl, _ = build.build_payload(full, stock, None)
    print(f"firmware : {', '.join((t['id'] for t in full))}")
    img = bytes(build.apply_writes(stock, full)[0]) + pl
    rt = [(int(t['append']['dest'], 16), build.payload_runtime(t, stock, None)) for t in full if t.get('append')]
    cm = {k: int(v, 16) for k, v in load('cpu-monitor')['symbols'].items()}
    sym = {k: int(v, 16) for k, v in own['symbols'].items()}
    check('arp_nrpn' in sym and 'arp_tick' in sym, 'arp_nrpn et arp_tick dans la charge utile')
    if FAIL:
        return 1
    r = D.Rig(img, rt, cm)
    got = []
    r.u.hooks[sym['arp_nrpn']] = lambda a: got.append((a[0], a[1])) or 0
    print("1. NRPN du canal FX par l'entrée MIDI")
    sent = [(202 + k, (t << 4 | v) << 7 | 5) for k, t, v in ((0, 0, 2), (1, 3, 3), (2, 5, 12), (3, 1, 7), (4, 4, 1))]
    for n, v in sent:
        got.clear()
        r.nrpn(6, n, v)
        check(got == [(n, v & ~127), (n, v)], f'1:{n - 128} valeur {v >> 7:#04x} : arp_nrpn{got}')
    for n in (207, 190):
        got.clear()
        r.nrpn(6, n, 0)
        check(got and all((g == (n, 0) for g in got)), f'1:{n - 128} (tout renvoyer) : arp_nrpn{got}')
    print('2. ce qui ne lui est pas destiné')
    for n, tr in ((201, 6), (208, 6), (202, 0), (202, 3)):
        got.clear()
        r.nrpn(tr, n, 3 << 7)
        check(not got, f"1:{n - 128} sur {('le canal FX' if tr == 6 else f'la piste {tr + 1}')} : rien ({got})")
    print()
    print('TOUT OK' if not FAIL else f'{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
