import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
from stock import OS
import argparse
import json
import pathlib
import struct
import sys
from unicorn import Uc, UC_ARCH_M68K, UC_MODE_BIG_ENDIAN, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
from unicorn import m68k_const as mk
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import os_file as T
TWEAK = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13' / '41-trig-hold.json'
BASE = build.BASE
FAIL = []
DTIM_HZ = 135168000
ISR_KEYS = 1074110052
SCAN = 1074265054
TICK = 1074264340
RAW = 1084723660
KEY_CB = 1084723804
SET_FUNC = 1074264796
POST = 1073749946
KEYEV_CTOR = 1074209676
GRID_KEY = 1073881986
SET_HOLD = 1074181952
UIS_PTR = 1090404888
STOP = 2667577344
STACK = 2650800128
UIS, VIEW, EVT, FAKE = (2466250752, 2466254848, 2466258944, 2466263040)

def check(ok, msg):
    print(('  ok    ' if ok else '  ECHEC ') + msg, flush=True)
    if not ok:
        FAIL.append(msg)

def key_bit(code, img):
    idx = struct.unpack('>i', img[1074835036 - BASE + 4 * code:][:4])[0]
    return (idx >> 3, 1 << (idx & 7))

class Rig:

    def __init__(self, img, t0=0):
        uc = self.uc = Uc(UC_ARCH_M68K, UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(mk.UC_CPU_M68K_ANY)
        uc.reg_write(mk.UC_M68K_REG_SR, 9984)
        uc.mem_map(1073741824, 37748736)
        uc.mem_write(BASE, img)
        uc.mem_map(2415919104, 268435456)
        uc.mem_map(4227858432, 1048576)
        uc.mem_write(STOP, b'NqNq')
        assert bytes(uc.mem_read(1074110416, 2)) == b'Ns'
        uc.mem_write(1074110416, b'Nu')
        self.bad = []
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda u, a, addr, s, v, d: self.bad.append(addr) or False)
        self.img, self.t0, self.now, self.queue, self.log = (img, t0, 0, [], [])
        self.trigs = {}
        stubs = {POST: self._post, 1074591846: lambda a: FAKE, 1073802896: lambda a: FAKE, 1073816760: lambda a: 0, 1073816594: lambda a: 0, 1073803784: lambda a: FAKE, 1073795020: lambda a: FAKE + 256, 1073830944: lambda a: int(self.trigs.get(a[1]) == 'note'), 1073831036: lambda a: int(self.trigs.get(a[1]) == 'lock'), 1073838920: lambda a: self._set(a[1], 'note'), 1073839024: lambda a: self._set(a[1], 'lock'), 1073839182: lambda a: self._set(a[1], None), 1074225338: lambda a: 0, 1074174852: lambda a: 0, 1074224956: lambda a: 0}
        for addr, fn in stubs.items():
            uc.hook_add(UC_HOOK_CODE, self._stub(fn), begin=addr, end=addr)
        uc.mem_write(UIS, bytes(512))
        uc.mem_write(UIS + 357, b'\x01\x01')
        uc.mem_write(VIEW, bytes(256))
        self.w32(UIS_PTR, UIS)
        self.w32(KEY_CB, SCAN)
        self.call(SET_FUNC, 1)
        self.raw = bytearray(4)
        self.next_tick = 0.0

    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack('>I', v & 4294967295))

    def r32(self, a):
        return struct.unpack('>I', self.uc.mem_read(a, 4))[0]

    def _stub(self, fn):

        def hook(uc, addr, size, ud):
            sp = uc.reg_read(mk.UC_M68K_REG_A7)
            args = struct.unpack('>4I', uc.mem_read(sp + 4, 16))
            uc.reg_write(mk.UC_M68K_REG_D0, fn(args) & 4294967295)
            uc.reg_write(mk.UC_M68K_REG_PC, struct.unpack('>I', uc.mem_read(sp, 4))[0])
            uc.reg_write(mk.UC_M68K_REG_A7, sp + 4)
        return hook

    def _post(self, a):
        typ, code, flags, ts = struct.unpack('>B3xIII', self.uc.mem_read(a[1], 16))
        if typ == 0:
            self.queue.append((code, flags, ts))
        return 0

    def _set(self, step, kind):
        self.log.append((self.now, 'trig', step, kind))
        if kind:
            self.trigs[step] = kind
        else:
            self.trigs.pop(step, None)
        return 0

    def call(self, fn, *args):
        sp = STACK - 256
        self.uc.mem_write(sp, struct.pack('>I' + 'I' * len(args), STOP, *[x & 4294967295 for x in args]))
        self.uc.reg_write(mk.UC_M68K_REG_A7, sp)
        self.uc.emu_start(fn, STOP, count=2000000)
        return self.uc.reg_read(mk.UC_M68K_REG_D0)

    def key(self, code, down):
        byte, bit = key_bit(code, self.img)
        self.raw[byte] = self.raw[byte] | bit if down else self.raw[byte] & ~bit

    def hold_mode(self):
        return self.uc.mem_read(UIS + 356, 1)[0]

    def step_ms(self):
        self.w32(4228317196, self.t0 + self.now * (DTIM_HZ // 1000))
        self.uc.mem_write(RAW, bytes(self.raw))
        self.call(ISR_KEYS)
        while self.next_tick <= self.now:
            self.call(TICK)
            self.next_tick += 1000 / 120
        while self.queue:
            code, flags, ts = self.queue.pop(0)
            self.call(KEYEV_CTOR, EVT, code, flags, ts, 127)
            before = self.hold_mode()
            self.call(GRID_KEY, VIEW, EVT)
            kind = 'maintien' if flags & 8 else 'appui' if flags & 1 else 'relâché'
            self.log.append((self.now, kind, code, flags))
            if not before and self.hold_mode():
                self.log.append((self.now, 'affiché', code, flags))
        self.now += 1

    def run(self, events, until):
        for _ in range(30):
            self.step_ms()
        self.log.clear()
        start = self.now
        for t in range(until):
            for ev in events.get(t, ()):
                if ev[0] == 'potard':
                    self.call(SET_HOLD, UIS, 1)
                    self.log.append((self.now, 'potard', 0, 0))
                else:
                    self.key(*ev)
            self.step_ms()
        if self.bad:
            check(False, f'accès hors mémoire : {[hex(a) for a in self.bad[:4]]}')
        return [(t - start, *rest) for t, *rest in self.log]

def shown_at(log):
    return next((t for t, kind, *_ in log if kind == 'affiché'), None)

def after(log):
    s = shown_at(log)
    return f'{s - 10} ms' if s else '-'

def press(img, step_kind, dur, t0=0, extra=None, func=False):
    rig = Rig(img, t0)
    if step_kind:
        rig.trigs[0] = step_kind
    ev = {10: [(16, True)], 10 + dur: [(16, False)]}
    if func:
        ev = {0: [(1, True)], 10: [(16, True)], 10 + dur: [(16, False)], 20 + dur: [(1, False)]}
    for t, e in (extra or {}).items():
        ev.setdefault(t, []).extend(e)
    log = rig.run(ev, dur + 700)
    return (rig.trigs.get(0), log)

def hook_tests(stock, img, tweak):
    syms = {k: int(v, 16) for k, v in tweak['symbols'].items()}
    sites = {1073882268: (OS('1bde2:6:be8cc62ec55a5ba8'), 'th_press'), 1073884484: (OS('19dde:6:f544c7c508fcf58d'), 'th_hold'), 1073884582: (OS('1aeaa:6:adcee64f0a772fb5'), 'th_release')}
    for va, (old, sym) in sites.items():
        ok = stock[va - BASE:va - BASE + 6].hex() == old and img[va - BASE:va - BASE + 6] == struct.pack('>HI', 20153, syms[sym])
        check(ok, f"{va:#x} : {old} d'origine, jsr {sym} dans l'OS modifié")
    rig = Rig(img)
    same = True
    for flags in range(64):
        rig.uc.mem_write(EVT, bytes(24))
        rig.uc.mem_write(EVT + 12, struct.pack('>II', 16 + flags % 16, flags))
        same &= rig.call(syms['th_press'], EVT) & 255 == rig.call(1074209936, EVT) & 255
    check(same, "th_press rend le bit FUNC comme 0x40072490 (64 valeurs d'indicateurs)")

def describe(final, start):
    return 'gardé' if final == start else 'effacé' if final is None else f'changé en trig de {final}'

def existing(stock, img):
    rows = []
    for dur in (100, 150, 170, 190, 250, 350, 450, 470, 520, 600, 1000, 1500):
        a, la = press(stock, 'note', dur)
        b, lb = press(img, 'note', dur)
        rows.append((dur, a, shown_at(la), b, shown_at(lb)))
        print(f"    appui de {dur:4d} ms : origine {describe(a, 'note'):6s} (réglages affichés : {after(la):6s}) ; modifié {describe(b, 'note'):6s} (affichés : {after(lb)})")
    by = {r[0]: r for r in rows}
    check(by[100][1] is None and by[150][1] is None and (by[250][1] == 'note'), 'origine : effacé à 100 et 150 ms, gardé à 250 ms (le défaut signalé)')
    check(all((by[d][3] is None for d in (100, 150, 170, 190, 250, 350, 450, 470))), "modifié : effacé pour tout appui jusqu'à 470 ms")
    check(all((by[d][3] == 'note' for d in (520, 600, 1000, 1500))), 'modifié : gardé à partir de 520 ms')
    sa = [by[d][2] for d in (250, 600, 1000)]
    sb = [by[d][4] for d in (600, 1000, 1500)]
    check(all((s is not None and 185 <= s - 10 <= 215 for s in sa)), f"origine : les réglages s'affichent 200 ms après l'appui ({[s - 10 for s in sa]} ms)")
    check(all((s is not None and 515 <= s - 10 <= 545 for s in sb)), f"modifié : les réglages s'affichent vers 533 ms ({[s - 10 for s in sb]} ms), plus de maintien avant")
    check(all((r[4] is None for r in rows if r[3] is None)), 'modifié : jamais affichés pour un trig effacé')

def empty(stock, img):
    for dur in (100, 300):
        a, la = press(stock, None, dur)
        b, lb = press(img, None, dur)
        check(a == b == 'note' and shown_at(la) == shown_at(lb), f"pas vide, appui de {dur} ms : trig posé et gardé, réglages affichés : {after(lb)}, comme à l'origine")

def knob(stock, img):
    for dur in (120, 300):
        extra = {10 + dur // 2: [('potard',)]}
        a, _ = press(stock, 'note', dur, extra=extra)
        b, _ = press(img, 'note', dur, extra=extra)
        check(a == b == 'note', f'tour de potard pendant un appui de {dur} ms : trig gardé (origine et modifié)')

def two_keys(stock, img):
    ev = {10: [(16, True)], 310: [(20, True)], 810: [(16, False)], 1110: [(20, False)]}
    for name, im in (('origine', stock), ('modifié', img)):
        rig = Rig(im)
        rig.trigs.update({0: 'note', 4: 'note'})
        rig.run(ev, 1600)
        check(rig.trigs == {0: 'note', 4: 'note'}, f'{name} : pas 0 tenu 800 ms, pas 4 appuyé pendant : les deux trigs restent')
    ev = {10: [(16, True)], 110: [(20, True)], 310: [(16, False)], 360: [(20, False)]}
    rig = Rig(img)
    rig.trigs.update({0: 'note', 4: 'note'})
    rig.run(ev, 900)
    check(rig.trigs == {}, 'modifié : deux appuis courts (300 et 250 ms) qui se chevauchent : les deux effacés')

def changes(stock, img):
    a, _ = press(stock, 'note', 300, func=True)
    b, _ = press(img, 'note', 300, func=True)
    check(a == 'note' and b == 'lock', f"FUNC + trig de note, 300 ms : origine {describe(a, 'note')}, modifié {describe(b, 'note')}")
    a, _ = press(stock, 'lock', 300)
    b, _ = press(img, 'lock', 300)
    check(a == 'lock' and b == 'note', f"trig de lock, 300 ms : origine {describe(a, 'lock')}, modifié {describe(b, 'lock')}")
    b, _ = press(img, 'lock', 800)
    check(b == 'lock', 'trig de lock, 800 ms : gardé')

def wrap(img):
    for dur, want in ((300, None), (800, 'note')):
        t0 = (1 << 32) - 150 * (DTIM_HZ // 1000)
        b, _ = press(img, 'note', dur, t0=t0)
        check(b == want, f"compteur qui reboucle pendant un appui de {dur} ms : {describe(b, 'note')}")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks appliqués avant (ex. 6ch-usbup,model-tg)')
    ap.add_argument('--syntakt', help='Syntakt_OS1.42.syx (ou 1.41), pour les moteurs du Syntakt')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    by_id = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in TWEAK.parent.glob('*.json') if f.name != 'device.json'}
    tweaks = [json.loads(by_id[i].read_text(encoding='utf-8')) for i in args.others.split(',') if i]
    tweak = json.loads(TWEAK.read_text(encoding='utf-8'))
    pl, _ = build.build_payload(tweaks, stock, args.syntakt)
    base = build.apply_writes(stock, tweaks)[0] + pl
    img = build.apply_writes(stock, tweaks + [tweak])[0] + pl
    print(f"firmware : {', '.join((t['id'] for t in tweaks + [tweak]))}")
    print('accroches')
    hook_tests(stock, img, tweak)
    print('trig existant, appui de durée croissante (mode grille, pas 0)')
    existing(base, img)
    print('pas vide')
    empty(base, img)
    print("tour de potard pendant l'appui")
    knob(base, img)
    print('deux trigs')
    two_keys(base, img)
    print('changements de trig au relâchement')
    changes(base, img)
    print('compteur du minuteur')
    wrap(img)
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
