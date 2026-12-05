import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import json
import pathlib
import random
import struct
import sys
from unicorn import UC_HOOK_CODE
from unicorn import m68k_const as mk
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import os_file as T
import test_usb_in as tu
import gen_mod_settings as gms
BASE = build.BASE
RX_START = 1073752162
RX_READ = 1073752800
DST = 1090407664
FAIL = []

def check(ok, msg):
    print(('  ok    ' if ok else '  !!    ') + msg)
    if not ok:
        FAIL.append(msg)

class Rx(tu.Usb):

    def __init__(self, img):
        super().__init__(img, 2)
        self.uc.mem_map(1245642752, 65536)
        self.rxq = []
        self.reused = 0
        self.dtds = set()

    def _prime(self, uc, addr, size, ud):
        sp = uc.reg_read(mk.UC_M68K_REG_A7)
        ep, dtd = struct.unpack('>II', uc.mem_read(sp + 4, 8))
        if ep == 3:
            if dtd in self.rxq:
                self.reused += 1
            self.w32(dtd + 48, self.r32(dtd + 8))
            self.rxq.append(dtd)
            self.dtds.add(dtd)
        self._ret(0)

    def run_rx(self, seconds, ppm=0.0, start_ms=20.0, jitter=200, seed=1):
        rnd = random.Random(seed)
        uf = tu.UFRAME * (1 + ppm * 1e-06)
        nblocks = int(seconds * 1500)
        t_start = start_ms * 12288
        st = {'lost': 0, 'zeros': 0, 'repeats': 0, 'skips': 0, 'frames': 0, 'slots': set(), 'q_min': 99}
        seq, k, expect, started = (0, 0, None, False)
        for n in range(nblocks):
            s = n * tu.BLOCK
            t_read = s + 40 + rnd.randrange(jitter + 1)
            while k * uf <= t_read:
                t = k * uf
                if not started and t >= t_start and (k % 8 == 0):
                    self.call(RX_START)
                    started = True
                fr = k & 16383
                self.w32(tu.FRINDEX, fr)
                self.w32(tu.FRAME_NO, k >> 3 & 2047)
                self.w32(tu.SOF_T + (fr & 31) * 8, int(t - self.r32(tu.STAMP) + 0.5) & 4294967295)
                if started:
                    nf = 6
                    st.setdefault('acc', 0.0)
                    st['acc'] += 6 * ppm * 1e-06
                    if st['acc'] >= 1:
                        nf += 1
                        st['acc'] -= 1
                    elif st['acc'] <= -1:
                        nf -= 1
                        st['acc'] += 1
                    data = b''.join((struct.pack('<II', seq + i << 4 | 0, seq + i << 4 | 1) for i in range(nf)))
                    seq += nf
                    if self.rxq:
                        dtd = self.rxq.pop(0)
                        buf = self.r32(dtd + 8)
                        st['slots'].add(buf)
                        self.uc.mem_write(buf, data)
                        tok = self.r32(dtd + 4)
                        length = self.r32(dtd + 32)
                        self.w32(dtd + 4, length - len(data) << 16 | tok & 65407)
                        cb = self.r32(dtd + 36)
                        if cb:
                            self.call(cb)
                    else:
                        st['lost'] += 1
                    st['q_min'] = min(st['q_min'], len(self.rxq))
                k += 1
            self.w32(tu.STAMP, s)
            self.w32(tu.BLKCNT, n)
            self.uc.mem_write(DST, bytes(256))
            self.call(RX_READ, DST, 32)
            if not started or n * tu.BLOCK < t_start + 20 * tu.BLOCK:
                continue
            for i in range(32):
                a, b = struct.unpack('>II', bytes(self.uc.mem_read(DST + 8 * i, 8)))
                if a == 0 and b == 0:
                    st['zeros'] += 1
                    expect = None
                    continue
                f = a >> 4
                if (a & 15, b & 15) != (0, 1) or b >> 4 != f:
                    st['skips'] += 1
                st['frames'] += 1
                if expect is not None:
                    if f < expect:
                        st['repeats'] += 1
                    elif f > expect:
                        st['skips'] += 1
                expect = f + 1
        if self.bad:
            FAIL.append(f'out-of-memory access: {[hex(a) for a in self.bad[:4]]}')
        st['reused'] = self.reused
        st['dtds'] = set(self.dtds)
        return st

def defects(st):
    return st['lost'] + st['zeros'] + st['repeats'] + st['skips'] + st.get('reused', 0)

def fixed_usbup(usbup):
    t = json.loads(json.dumps(usbup))
    seen = set()
    for w in t['writes']:
        va = w['off'] + BASE
        if va in gms.USB6_FIX:
            assert len(gms.USB6_FIX[va]) == len(w['new'])
            w['new'] = gms.USB6_FIX[va]
            seen.add(va)
    assert seen == set(gms.USB6_FIX), seen
    for va, old, new in gms.USB6_STATIC:
        t['writes'].append({'off': va - BASE, 'old': old, 'new': new})
    t['writes'].sort(key=lambda w: w['off'])
    return t

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--seconds', type=float, default=2)
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    usbup = json.loads((tu.DEV / '11-6ch-usbup.json').read_text(encoding='utf-8'))
    static = {'id': 'static', 'writes': [{'off': va - BASE, 'old': o, 'new': n} for va, o, n in gms.USB6_STATIC]}
    imgs = {'stock (2CH)': (stock, 16, (2147523456, 2147524352)), '2CH with the pool of 16 dTDs (mod-settings in 2CH)': (build.apply_writes(stock, [static])[0], 16, (2147523456, 2147524352)), '6CH before the fix (ring 5, 16 dTDs)': (build.apply_writes(stock, [usbup])[0], 5, (2147524072, 2147524352)), '6CH with the fix (ring 16 at 0x80008c00, pool of 16 dTDs)': (build.apply_writes(stock, [fixed_usbup(usbup)])[0], 16, (2147519488, 2147520512))}
    print(f'1. receive path, {args.seconds:g} s per run, starts x clock offsets x interrupt jitter')
    for label, (img, ring, (lo, hi)) in imgs.items():
        tot, worst, slots, dtds, reused, runs = (0, None, set(), set(), 0, 0)
        for start in (20.0, 20.3, 20.55):
            for ppm in (-100, 0, 100):
                for jitter in (0, 1500, 4000):
                    st = Rx(img).run_rx(args.seconds, ppm=ppm, start_ms=start, jitter=jitter, seed=int(start * 100))
                    runs += 1
                    tot += defects(st) > 0
                    slots |= st['slots']
                    dtds |= st['dtds']
                    reused += st['reused']
                    worst = st if worst is None or defects(st) > defects(worst) else worst
        inside = all((lo <= b and b + 56 <= hi for b in slots))
        apart = all((not (d < b + 56 and b < d + 64) for b in slots for d in dtds))
        msg = f"{label}: {runs - tot}/{runs} runs without a defect, {len(slots)} distinct buffers in {lo:#x}..{hi:#x}: {inside}, apart from the {len(dtds)} dTDs: {apart}, dTDs queued again while held: {reused}; worst run: {worst['frames']} frames, {worst['lost']} packets lost, {worst['zeros']} zero frames, {worst['repeats']} repeated, {worst['skips']} skipped, free dTDs >= {worst['q_min']}"
        if 'before' in label:
            check(tot == runs, msg + ' (the reported problem)')
        else:
            check(tot == 0 and len(slots) == ring and inside and apart and (reused == 0), msg)
    print('FAILED: ' + '; '.join(FAIL) if FAIL else 'all good')
    raise SystemExit(1 if FAIL else 0)
if __name__ == '__main__':
    main()
