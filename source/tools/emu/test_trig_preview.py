import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import json
import pathlib
import sys
from unicorn import UC_HOOK_CODE
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import os_file as T
import test_trig_hold as H
DEV = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13'
BASE = build.BASE
FAIL = []
GATE = 1075087914
OLD = bytes.fromhex('4eb94005481a4a8066000138')
NEW = bytes.fromhex('4eb94005481ae28865000138')
SEQ_STATE = 1074087962
SEQ_A, SEQ_B = (1084721268, 1084721212)
MIDI_STOP = 1074268786
CLOCK_RX = 1084686660
BUILD_EV, SEND_EV, SET_PAGE = (1074088142, 1074340118, 1073822040)
PAT, KIT = (2466316288, 2466381824)
PAGE, STEP = (15, 16)
STATES = {0: 'arrêt', 1: 'lecture', 2: 'pause'}

def check(ok, msg):
    print(('  ok    ' if ok else '  ECHEC ') + msg, flush=True)
    if not ok:
        FAIL.append(msg)

class Rig(H.Rig):

    def __init__(self, img):
        super().__init__(img)
        self.previews, self.pages = ([], [])
        stubs = {BUILD_EV: self._build, SEND_EV: lambda a: 0, SET_PAGE: self._page, 1073803838: lambda a: H.FAKE, 1073832962: lambda a: 16, 1073802128: lambda a: H.FAKE, 1074092788: lambda a: 0}
        for addr, fn in stubs.items():
            self.uc.hook_add(UC_HOOK_CODE, self._stub(fn), begin=addr, end=addr)
        self.uc.mem_write(PAT, bytes(32768))
        self.uc.mem_write(KIT, bytes(4096))
        self.w32(1084721276, PAT)
        self.w32(1084721288, KIT)

    def _post(self, a):
        if a[0] == self.r32(1075088592):
            return super()._post(a)
        return 0

    def _build(self, a):
        self.previews.append((self.now, a[3]))
        return 0

    def _page(self, a):
        self.pages.append(self.now)
        return 0

    def seq(self, state):
        self.w32(SEQ_A, state)
        self.w32(SEQ_B, state)

    def midi_stop(self):
        self.w32(CLOCK_RX, 1)
        self.call(MIDI_STOP, 0, 0, 0)
        return self.call(SEQ_STATE)

def variant(img, code):
    out = bytearray(img)
    o = GATE - BASE
    assert out[o:o + 12] in (OLD, NEW), out[o:o + 12].hex()
    out[o:o + 12] = code
    return bytes(out)

def taps(rig, n):
    ev = {10: [(STEP, True)]}
    t = 300
    for _ in range(n):
        ev.setdefault(t, []).append((PAGE, True))
        ev.setdefault(t + 100, []).append((PAGE, False))
        t += 300
    ev.setdefault(t, []).append((STEP, False))
    rig.trigs[0] = 'note'
    rig.run(ev, t + 300)
    return (len(rig.previews), len(rig.pages), rig.trigs.get(0))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks (ex. 6ch-usbup,model-tg,arp,trig-hold)')
    ap.add_argument('--syntakt', help='Syntakt_OS1.42.syx (ou 1.41), pour les moteurs du Syntakt')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    by_id = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in DEV.glob('*.json') if f.name != 'device.json'}
    load = lambda i: json.loads(by_id[i].read_text(encoding='utf-8'))
    others = [i for i in args.others.split(',') if i]
    ids = others if any((i.startswith('model-tg') for i in others)) else ['trig-preview'] + others
    tweaks = [load(i) for i in ids]
    pl, _ = build.build_payload(tweaks, stock, args.syntakt)
    fixed = build.apply_writes(stock, tweaks)[0] + pl
    orig = variant(fixed, OLD)
    print(f"firmware : {', '.join(ids)}")
    print('octets')
    o = GATE - BASE
    check(stock[o:o + 12] == b'\xff' * 12, f"{GATE:#x} : zone libre dans l'OS d'origine")
    for i in ids:
        if i in ('trig-preview', 'model-tg', 'model-tg-st'):
            img = build.apply_writes(stock, [load(i)])[0]
            check(img[o:o + 12] == NEW, f'{i} : lsr.l #1,d0 ; bcs.w après jsr 0x4005481a')
    print("Stop MIDI reçu, séquenceur à l'arrêt")
    for name, img in (('origine', orig), ('retouché', fixed)):
        rig = Rig(img)
        before = rig.call(SEQ_STATE)
        after = rig.midi_stop()
        check(before == 0 and after == 2, f'{name} : 0x4005481a rend {before} puis {after} (pause)')
    print("écoute selon l'état du séquenceur (pas 1 tenu, PAGE)")
    want = {('origine', 0): (1, 0), ('origine', 1): (0, 1), ('origine', 2): (0, 1), ('retouché', 0): (1, 0), ('retouché', 1): (0, 1), ('retouché', 2): (1, 0)}
    for name, img in (('origine', orig), ('retouché', fixed)):
        for state, label in STATES.items():
            rig = Rig(img)
            rig.seq(state)
            n, p, trig = taps(rig, 1)
            ok = (n, p) == want[name, state] and trig == 'note'
            check(ok, f"{name}, {label:7s} : {n} écoute, {p} page tournée, trig {('gardé' if trig else 'perdu')}")
    print('après un Stop MIDI : pas tenu, trois appuis sur PAGE')
    for name, img, exp in (('origine', orig, (0, 3)), ('retouché', fixed, (3, 0))):
        rig = Rig(img)
        rig.midi_stop()
        n, p, trig = taps(rig, 3)
        check((n, p) == exp and trig == 'note', f"{name} : {n} écoutes, {p} pages tournées, trig {('gardé' if trig else 'perdu')}")
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
