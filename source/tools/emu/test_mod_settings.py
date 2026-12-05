import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import contextlib
import io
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
import test_multiline_browser as MB
import os_file as T
import test_usb_in as U
ROOT = HERE.parent.parent
DEV = ROOT / 'tweaks' / 'model-cycles_OS1.13'
BASE = build.BASE
STOP, STACK = (2415919360, 2415984640)
CANVAS, BUF, HEAP = (2449489920, 2449494016, 2483027968)
REC = 1078893440
CFG_CTOR, CFG_SIZE = (1073987892, 664)
USB_SETUP = 1073761856
FAIL = []

def check(ok, msg):
    print(('  ok    ' if ok else '  FAIL  ') + msg, flush=True)
    if not ok:
        FAIL.append(msg)
    return ok

class UI:

    def __init__(self, img):
        uc = self.uc = Uc(UC_ARCH_M68K, UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(mk.UC_CPU_M68K_ANY)
        uc.reg_write(mk.UC_M68K_REG_SR, 9984)
        uc.mem_map(1073741824, 37748736)
        uc.mem_write(BASE, img)
        uc.mem_map(2147483648, 131072)
        uc.mem_map(2415919104, 134217728)
        uc.mem_write(STOP, b'NqNq')
        self.heap, self.bad, self.hooks, self.watch, self.trace, self.count = (HEAP, [], {}, {}, [], 0)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda u, a, addr, s, v, d: self.bad.append(addr) or False)
        uc.hook_add(UC_HOOK_CODE, self._hook)
        self.hooks[1074266848] = lambda a: self.alloc(a[0])
        self.hooks[1074266860] = lambda a: 0
        self.call(1074691276)
        self.call(1074444216, 1, 65535)
        self.call(1074200946, CANVAS, 128, 64, BUF, BUF + 2048)

    def alloc(self, n):
        a, self.heap = (self.heap, self.heap + (n + 15 & ~15))
        self.uc.mem_write(a, bytes(n))
        return a

    def u32(self, a):
        return struct.unpack('>I', self.uc.mem_read(a, 4))[0]

    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack('>I', v & 4294967295))

    def cstr(self, a):
        return bytes(self.uc.mem_read(a, 64)).split(b'\x00')[0].decode(errors='replace')

    def _hook(self, uc, addr, size, ud):
        self.count += 1
        if addr in self.watch:
            sp = uc.reg_read(mk.UC_M68K_REG_A7)
            self.trace.append((self.watch[addr], struct.unpack('>8I', uc.mem_read(sp + 4, 32))))
        if addr in self.hooks:
            sp = uc.reg_read(mk.UC_M68K_REG_A7)
            ret = self.hooks[addr](struct.unpack('>8I', uc.mem_read(sp + 4, 32)))
            uc.reg_write(mk.UC_M68K_REG_D0, (ret or 0) & 4294967295)
            uc.reg_write(mk.UC_M68K_REG_PC, self.u32(sp))
            uc.reg_write(mk.UC_M68K_REG_A7, sp + 4)

    def call(self, fn, *args, a0=None, count=50000000):
        sp = STACK - 1024
        self.uc.mem_write(sp, struct.pack('>I' + 'I' * len(args), STOP, *[a & 4294967295 for a in args]))
        self.uc.reg_write(mk.UC_M68K_REG_A7, sp)
        if a0 is not None:
            self.uc.reg_write(mk.UC_M68K_REG_A0, a0)
        self.bad.clear()
        self.uc.emu_start(fn, STOP, count=count)
        if self.uc.reg_read(mk.UC_M68K_REG_A7) != sp + 4:
            FAIL.append(f'stack not balanced after {fn:#x}')
        return self.uc.reg_read(mk.UC_M68K_REG_D0)

    def image(self, n):
        return bytes(self.uc.mem_read(BASE, n))

    def count_items(self, view):
        return self.call(self.u32(self.u32(view) + 12), view)

    def items(self, view):
        begin = self.u32(view + 4)
        return [self.u32(begin + 8 * i) for i in range(self.count_items(view))]

    def label(self, item):
        out = self.alloc(4)
        self.call(1074213430, item, a0=out)
        return self.cstr(self.u32(out))

    def draw(self, view):
        self.uc.mem_write(BUF, bytes(2048))
        self.trace.clear()
        self.call(self.u32(self.u32(view) + 120), view, CANVAS)
        buf = bytes(self.uc.mem_read(BUF, 1024))
        return [[struct.unpack('>I', buf[8 * x + 4 * (y // 32):8 * x + 4 * (y // 32) + 4])[0] >> 31 - y % 32 & 1 for x in range(128)] for y in range(64)]

    def move(self, view, n):
        self.call(1074210084, view, n)

def os_tweaks(extra, mods=None):
    by_id = {}
    for f in DEV.glob('[0-9]*.json'):
        t = json.loads(f.read_text(encoding='utf-8'))
        by_id[t['id']] = t
    if mods:
        ids = [i.strip() for i in mods.split(',') if i.strip()]
    else:
        ids = json.loads((ROOT / 'os.json').read_text(encoding='utf-8'))['tweaks']
    ids = [i for i in ids if i not in extra] + list(extra)
    return (by_id, sorted((by_id[i] for i in ids), key=lambda t: t['order']))

def build_img(stock, tweaks, syntakt, md=None):
    with contextlib.redirect_stdout(io.StringIO()):
        p, _ = build.apply_writes(stock, tweaks)
        pl, _ = build.build_payload(tweaks, stock, os_dsp)
    return (bytes(p), bytes(p) + pl)

def state_ranges(t):
    s = {k: int(v, 16) for k, v in t['symbols'].items()}
    return [(s['saved'], s['saved'] + 100), (s['page_h'], s['page_h'] + 8), (s['icon_bm'], s['icon_bm'] + 28), (s['usb6_on'], s['usb6_on'] + 1)]

def same_outside(a, b, ranges):
    skip = set()
    for lo, hi in ranges:
        skip.update(range(lo - BASE, hi - BASE))
    return [i + BASE for i in range(min(len(a), len(b))) if a[i] != b[i] and i not in skip]

def writes_tests(stock, os_img, six_img, ms, six, sites):
    print('1. writes')
    runtime = {r['off']: r['len'] for r in ms['runtime']}
    check(all((os_img[o:o + n] == stock[o:o + n] for o, n in runtime.items())), f'the {len(runtime)} RUNTIME sites keep their stock bytes in the OS ({sum(runtime.values())} bytes)')
    six_w = {w['off']: w for w in six['writes']}
    shared = [w for w in ms['writes'] if w['off'] in six_w]
    import gen_mod_settings as G
    check(all((six_w[w['off']] == w for w in shared)) and len(shared) + len(runtime) == len(six['writes']), f'the {len(shared)} other writes of 6ch-usbup are the same whole writes')
    six_img = bytearray(six_img)
    for va, new in getattr(G, 'USB6_FIX', {}).items():
        six_img[va - BASE:va - BASE + len(new) // 2] = bytes.fromhex(new)
    six_img = bytes(six_img)
    applied = bytearray(os_img)
    for va, new in sites:
        applied[va - BASE:va - BASE + len(new)] = new
    own = [(w['off'] + BASE, w['off'] + BASE + len(w['new']) // 2) for w in ms['writes'] if w['off'] not in six_w]
    diff = same_outside(bytes(applied), six_img, own)
    check(not diff, f"OS + mod-settings with its RUNTIME bytes = OS + 6ch-usbup with the receive fix, apart from mod-settings' own writes ({len(own)}: code, masks, hooks)" + (f' ; differ: {diff[:6]}' if diff else ''))
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    hook = {w['off'] + BASE: bytes.fromhex(w['new']) for w in ms['writes']}
    check(hook[1073990042] == struct.pack('>HI', 20217, s['cfg_tail']) and hook[1073764204] == struct.pack('>HI', 17913, s['usb_boot']) and (stock[1073764294 - BASE:1073764296 - BASE] == b'N\x92'), 'hooks: jmp cfg_tail at the end of the Config Menu, lea usb_boot,a2 at start-up, still called by jsr (a2) at 0x400057c6')

def set_record(u, value=None, damaged=False):
    if value is None:
        u.uc.mem_write(REC, bytes(16))
        return
    rec = bytearray(b'MODS' + bytes([1, value]) + bytes(10))
    rec[15] = 90 + sum(rec[4:15]) & 255
    if damaged:
        rec[15] ^= 16
    u.uc.mem_write(REC, bytes(rec))

def boot_tests(img, ms, sites, n):
    print('2. start-up (usb_boot, called as 0x400057c6 calls the USB set-up)')
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    ranges = state_ranges(ms)
    for label, rec in (('no record', None), ('a damaged record', 'bad'), ('2CH', 0), ('an unknown value (2)', 2), ('6CH', 1)):
        u = UI(img)
        before = u.image(n)
        set_record(u, 1 if rec == 'bad' else rec, damaged=rec == 'bad')
        u.w32(2147531924, 12)
        u.w32(2147531920, 15)
        seen = []
        u.hooks[USB_SETUP] = lambda a: seen.append((a[0], all((bytes(u.uc.mem_read(va, len(nw))) == nw for va, nw in sites)), u.count))
        u.count = 0
        u.call(s['usb_boot'], 5)
        after = u.image(n)
        if rec == 1:
            expect = bytearray(before)
            for va, nw in sites:
                expect[va - BASE:va - BASE + len(nw)] = nw
            diff = same_outside(after, bytes(expect), ranges)
            check(seen and seen[0][:2] == (5, True) and (not diff) and (u.u32(2147531924) == 0) and (u.u32(2147531920) == 0), f'{label}: the 15 changes made before the USB set-up, called once with the mode (5); ring indices cleared; nothing else changed')
        else:
            diff = same_outside(after, before, [])
            check(len(seen) == 1 and seen[0][:2] == (5, False) and (not diff) and (u.u32(2147531924) == 12), f"{label}: USB set-up called once with the mode (5), image and ring indices unchanged, {(seen[0][2] if seen else '?')} instructions before it")

def menu_tests(img, os_img_without, ms, png):
    print('3. menus (the real Config Menu constructor and drawing)')
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    ref = UI(os_img_without)
    rcfg = ref.alloc(CFG_SIZE)
    ref.call(CFG_CTOR, rcfg)
    ref_labels = [ref.label(i) for i in ref.items(rcfg)]
    u = UI(img)
    cfg = u.alloc(CFG_SIZE)
    u.call(CFG_CTOR, cfg)
    items = u.items(cfg)
    labels = [u.label(i) for i in items]
    check(len(ref_labels) == 8 and labels[:8] == ref_labels and (labels[8:] == ['Mods']), f"Config Menu: {', '.join(labels)} (without the mod: {len(ref_labels)} lines, the same eight)")
    u.watch = {1074208164: 'icon', 1074207760: 'value'}
    u.move(cfg, 8)
    shots = [u.draw(cfg)]
    icons = [a for name, a in u.trace if name == 'icon']
    check(not u.bad and any((a[1] == s['icon_bm'] and a[2] == 96 for a in icons)) and (u.u32(s['icon_bm'] + 16) == s['ICON_MODS']) and (u.u32(s['icon_bm'] + 20) == 1075243392), 'line 9: its icon drawn under the label (a Bitmap: our image, the kept copy of the 31 x 22 masks)')
    page = u.u32(s['page_h']) - 56
    plabels = [u.label(i) for i in u.items(page)]
    shots.append(u.draw(page))
    title = (u.cstr(u.u32(page + 148)), u.cstr(u.u32(page + 556)))
    values = [u.cstr(a[7]) for name, a in u.trace if name == 'value']
    check(plabels == ['USB Out'] and values == ['2CH'] and (title == ('Mod', 'Setup')), f"page {' '.join(title)}: lines {plabels}, value {values}")
    pushed = []
    u.hooks[1074222932] = lambda a: pushed.append((a[0], u.u32(a[1]), u.u32(a[1] + 4)))
    ctrl = u.u32(s['page_h'] + 4)
    uses = u.u32(ctrl + 4)
    st, clo = (u.alloc(16), u.alloc(4))
    u.w32(clo, cfg)
    u.w32(st, clo)
    u.call(s['mods_open'], st)
    check(pushed == [(cfg, page + 56, ctrl)] and u.u32(ctrl + 4) == uses, f"Mods pressed: the Config Menu pushes the page's view ({page + 56:#x}); the copy of the shared pointer is released (use count {uses})")
    return (u, cfg, page, shots)

def switch_tests(u, page, ms, sites, n, shots):
    print('4. switch (LEVEL/DATA pressed on USB Audio)')
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    ranges = state_ranges(ms)
    log = []
    sites_new = lambda: all((bytes(u.uc.mem_read(va, len(nw))) == nw for va, nw in sites))
    moving = [(va, nw) for va, nw in sites if bytes(u.uc.mem_read(va, len(nw))) != nw]
    sites_any = lambda: any((bytes(u.uc.mem_read(va, len(nw))) == nw for va, nw in moving))
    u.hooks[1074022840] = lambda a: log.append('save')
    u.hooks[1073761690] = lambda a: log.append(('stop', sites_any()))
    u.hooks[1073761716] = lambda a: log.append(('restart', sites_new()))
    pushes = []
    cache_loop = s['cache_sync'] + 4
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: pushes.append(a), begin=cache_loop, end=cache_loop + 20)
    lines = []
    u.watch = {1074207760: 'value', s['cache_push']: 'line'}
    st, clo = (u.alloc(16), u.alloc(4))
    u.w32(clo, page)
    u.w32(st, clo)
    before = u.image(n)
    u.w32(2147531924, 12)
    u.w32(2147531920, 15)
    u.uc.reg_write(mk.UC_M68K_REG_SR, 8192)
    u.uc.reg_write(mk.UC_M68K_REG_CR_CACR, 2769084672)
    u.call(s['usb_press'], st)
    after = u.image(n)
    expect = bytearray(before)
    for va, nw in sites:
        expect[va - BASE:va - BASE + len(nw)] = nw
    diff = same_outside(after, bytes(expect), ranges)
    rec = bytes(u.uc.mem_read(REC, 16))
    cpush = sum((1 for a in pushes if u.uc.mem_read(a, 2) == b'\xf4\xe8'))
    lines = sorted({a[0] for name, a in u.trace if name == 'line'})
    want = sorted({va for va, nw in sites} | {va + len(nw) - 1 for va, nw in sites})
    check(log == ['save', ('stop', False), ('restart', True)], 'order: settings saved, USB stopped with the stock driver, changes made, USB restarted')
    check(not diff and u.u32(2147531924) == 0 and (u.u32(2147531920) == 0), '6CH: the image is the one before with the 6CH bytes (6ch-usbup + receive fix), nothing else; ring indices cleared' + (f' ; differ: {[hex(x) for x in diff[:6]]}' if diff else ''))
    check(rec[:6] == b'MODS\x01\x01' and rec[15] == 90 + sum(rec[4:15]) & 255, f'record: {rec.hex()} (MODS, version 1, USB 6CH, check byte)')
    check(u.uc.reg_read(mk.UC_M68K_REG_SR) & 1792 == 0 and lines == want and (u.uc.reg_read(mk.UC_M68K_REG_CR_CACR) == 2752307456) and (cpush == 1024), f"interrupt level restored; cache pushed at the first and last byte of each site ({len(lines)} addresses), then over {cpush} sets and ways (256 x 4), then CACR = 0xa40ce100 (the OS's 0xa50ce100 without DCINVA)")
    shots.append(u.draw(page))
    values = [u.cstr(a[7]) for name, a in u.trace if name == 'value']
    check(values == ['6CH'], f'value shown: {values}')
    log.clear()
    u.call(s['usb_press'], st)
    back = u.image(n)
    diff = same_outside(back, before, ranges)
    rec = bytes(u.uc.mem_read(REC, 16))
    check(log == ['save', ('stop', True), ('restart', False)] and (not diff) and (rec[5] == 0), "pressed again: saved 2CH, USB stopped, the driver's bytes put back (the image before, byte for byte), USB restarted" + (f' ; differ: {[hex(x) for x in diff[:6]]}' if diff else ''))
    ok = True
    for k in range(6):
        u.call(s['usb_press'], st)
        ok &= not same_outside(u.image(n), bytes(expect) if k % 2 == 0 else before, ranges)
    check(ok, 'six more presses: 6CH, 2CH, ... each time the same two images')
    return (after, back)

def settings_tests(img, ms):
    print('5. settings')
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    u = UI(img)
    saved = []
    u.hooks[1074596368] = lambda a: 2432696320
    u.hooks[1074319162] = lambda a: saved.append((u.u32(a[1] + 4), u.u32(a[1] + 8)))
    u.hooks[1073761690] = lambda a: 0
    u.hooks[1073761716] = lambda a: 0
    u.call(1074650866)
    u.call(1074022862)
    ok_before = u.call(1074023232) & 255
    st, clo = (u.alloc(16), u.alloc(4))
    u.w32(clo, 0)
    u.w32(st, clo)
    u.hooks[1074225282] = lambda a: 0
    saved.clear()
    u.call(s['usb_press'], st)
    rec = bytes(u.uc.mem_read(REC, 16))
    inside = saved and saved[-1][0] <= REC and (REC + 16 <= saved[-1][0] + saved[-1][1])
    ok_after = u.call(1074023232) & 255
    check(ok_before == 1 and ok_after == 1 and inside, f"the record ({REC:#x}, 16 bytes) is in the block the OS saves ({saved[-1][0]:#x}, {saved[-1][1]} bytes, flash 0x78000); the OS's settings stay valid (0x40044b40)" if saved else 'no save seen')
    u.call(1074024052, 3)
    check(bytes(u.uc.mem_read(REC, 16)) == rec and u.call(s['mods_get'], 0) == 1, 'an OS setting changed afterwards: the record is unchanged, still 6CH')

def stream_tests(stock, ms, after, back, seconds):
    print(f'6. USB stream after switching (controller model of test_usb_in.py, {seconds:g} s per run)')
    tw = {w['off'] + BASE: w for w in ms['writes']}
    hooks = {'isr': int(tw[1074105504]['new'][4:], 16), 'end': int(tw[1074107282]['new'][4:], 16)}
    n = len(stock)
    for label, img, ch, ring in (('6CH', after[:n], 6, 9), ('back to 2CH', back[:n], 2, 16)):
        res = U.summary(U.scenario(img, ch, seconds, hooks, starts=(20.0, 20.33), ppms=(-100, 100)))
        for name, (bad, cnt, d, lo, hi) in res.items():
            check(bad == 0 and lo >= 1, f'{label}, {name}: {cnt - bad}/{cnt} runs without a defect, queue {lo}..{hi} of {ring}')
    for idx in (12, 0):
        usb = U.Usb(after[:n], 6, hooks)
        usb.w32(2147531924, idx)
        usb.call(U.START, 1)
        bufs = [usb.r32(d + 8) for d in usb.queue]
        out = [b for b in bufs if not 2147522560 <= b < 2147522560 + 9 * 168]
        if idx:
            check(bufs and bufs[0] == 2147522560 + idx * 168 and out, f'6CH stream started with index {idx} left from 2CH: slot {bufs[0]:#x} outside the ring (0x80009800..{2147522560 + 9 * 168:#x}): the switch must clear it')
        else:
            check(len(bufs) == 8 and (not out), f'index cleared: the {len(bufs)} slots primed are in the ring')

def nrpn_tests(stock_img, img, ms, sites, n, cpu, cpu_only=None):
    print('7. USB audio mode by NRPN 1:47 on the FX channel')
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    ranges = state_ranges(ms) + [(s['mods_req'], s['mods_req'] + 1)]

    def rig(image):
        u = UI(image)
        u.call(1074111092)
        obj, model = (u.alloc(16), u.alloc(131072))
        u.call(1073789146, obj, model)
        log = []
        u.hooks[1074022840] = lambda a: log.append('save')
        u.hooks[1073761690] = lambda a: log.append('stop')
        u.hooks[1073761716] = lambda a: log.append('restart')
        u.hooks[1074225282] = lambda a: 0
        return (u, obj, log)

    def nrpn(u, obj, number, value):
        fn = u.u32(u.u32(obj) + 76)
        return (fn, u.call(fn, obj, number, value, 0, 0) & 255)

    def outcome(u, obj, number, value):
        try:
            return nrpn(u, obj, number, value)[1]
        except Exception:
            return ('stopped', u.uc.reg_read(mk.UC_M68K_REG_PC))
    a, ao, alog = rig(stock_img)
    lk = [a.call(1074112814, 6, m, 175) for m in range(6)]
    fn, r = nrpn(a, ao, 175, 1 << 7)
    before = a.image(n)
    check(fn == 1073787970 and all((x == 0 for x in lk)) and (r == 0) and (not alog), f"stock OS: NRPN 1:47 on the FX channel has no parameter (0x4005a92e(6, m, 175) = {lk}), the FX accessor's NRPN method ({fn:#x}) returns {r}: unused")
    b, bo, log = rig(img)
    b.uc.reg_write(mk.UC_M68K_REG_SR, 8192)
    b.uc.reg_write(mk.UC_M68K_REG_CR_CACR, 2769084672)
    req = lambda: b.uc.mem_read(s['mods_req'], 1)[0]
    sites6 = lambda: all((bytes(b.uc.mem_read(va, len(nw))) == nw for va, nw in sites))
    img0 = b.image(n)
    fn, r = nrpn(b, bo, 175, 1 << 7)
    check(fn == 1073787970 and r == 0 and (req() == 2) and (not log) and (not same_outside(b.image(n), img0, ranges)), f'NRPN 1:47 = 1 (CC 6 = 1): returns {r} as stock, only noted (mods_req {req()}); in MIDI receive nothing saved, USB neither stopped nor restarted, no byte of the driver changed ({log})')
    b.call(s['mods_tick'])
    check(log == ['save', 'stop', 'restart'] and req() == 0 and sites6() and (b.call(s['mods_get'], 0) == 1), f'UI clock (mods_tick): saved, USB stopped, 6CH changes made, USB restarted ({log}); setting 6CH')
    log.clear()
    b.call(s['mods_tick'])
    check(not log, 'next tick: nothing more')
    nrpn(b, bo, 175, 1 << 7)
    b.call(s['mods_tick'])
    check(not log and sites6(), 'NRPN 1:47 = 1 again (already 6CH): nothing done')
    nrpn(b, bo, 175, 0)
    noted = req()
    b.call(s['mods_tick'])
    check(noted == 1 and log == ['save', 'stop', 'restart'] and (b.call(s['mods_get'], 0) == 0) and (not same_outside(b.image(n), img0, ranges)), f'NRPN 1:47 = 0: noted ({noted}), then 2CH: the image as before, byte for byte ({log})')
    log.clear()
    ok = True
    for v in (2 << 7, 5 << 7, 127 << 7, 3 << 7 | 5):
        nrpn(b, bo, 175, v)
        ok &= req() == 0
        b.call(s['mods_tick'])
    check(ok and (not log) and (b.call(s['mods_get'], 0) == 0), 'NRPN 1:47 = 2, 5, 127: ignored (nothing noted, nothing done)')
    diff = []
    for number in [x for x in range(0, 16384, 7) if x != 175] + [x for x in range(160, 192) if x != 175]:
        for v in (0, 64 << 7, 16383):
            ra, rb = (outcome(a, ao, number, v), outcome(b, bo, number, v))
            if ra != rb:
                diff.append((number, v, ra, rb))
    check(not diff and req() == 0, f'every other NRPN number: the same answer as stock ({len(diff)} differ)')
    if cpu:
        c = {k: int(v, 16) for k, v in cpu['symbols'].items()}
        b.uc.mem_write(s['mods_req'], b'\x02')
        b.uc.reg_write(mk.UC_M68K_REG_SR, 9984)
        b.call(c['cm_led'])
        at7 = list(log)
        b.uc.reg_write(mk.UC_M68K_REG_SR, 8192)
        b.call(c['cm_led'])
        check(not at7 and log == ['save', 'stop', 'restart'] and sites6(), f"CPU monitor's UI clock (cm_led -> cm_ext -> cm_mods -> mods_tick): nothing at IPL 7, switched at IPL 0 ({log})")
        u = UI(cpu_only)
        seen = []
        u.hooks[1073761690] = lambda a: seen.append('stop')
        u.uc.reg_write(mk.UC_M68K_REG_SR, 8192)
        u.call(c['cm_led'])
        check(not seen and (not u.bad), 'CPU monitor without Mod Settings: cm_mods calls nothing (stock bytes at 0x4003c99a)')
    else:
        print('  (cpu-monitor not in this firmware: the UI clock is not tested)')

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--syntakt', required=True, help="Syntakt_OS1.42.syx (or 1.41), for the OS's Syntakt engines")
    ap.add_argument('--mods', help="liste des tweaks du firmware (ex. ceux de build-18m.sh) à la place d'os.json")
    ap.add_argument('--seconds', type=float, default=1, help='length of each USB stream run')
    ap.add_argument('--png', help='folder for screen pictures')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    by_id, tweaks = os_tweaks(['mod-settings'], args.mods)
    ms, six = (by_id['mod-settings'], by_id['6ch-usbup'])
    import gen_mod_settings as G
    sites, _ = G.split_six(stock)
    os_sec, img = build_img(stock, tweaks, args.syntakt, args.md)
    without = [t for t in tweaks if t['id'] != 'mod-settings']
    six_sec, _ = build_img(stock, without + [six], args.syntakt, args.md)
    _, img_without = build_img(stock, without, args.syntakt, args.md)
    print(f"firmware: {', '.join((t['id'] for t in tweaks))}")
    n = len(stock)
    writes_tests(stock, os_sec, six_sec, ms, six, sites)
    boot_tests(img, ms, sites, n)
    u, cfg, page, shots = menu_tests(img, img_without, ms, args.png)
    after, back = switch_tests(u, page, ms, sites, n, shots)
    settings_tests(img, ms)
    stream_tests(stock, ms, after, back, args.seconds)
    _, img_stock = build_img(stock, [], args.syntakt, args.md)
    cpu = by_id['cpu-monitor'] if any((t['id'] == 'cpu-monitor' for t in tweaks)) else None
    nrpn_tests(img_stock, img, ms, sites, n, cpu, build_img(stock, [cpu], args.syntakt, args.md)[1] if cpu else None)
    if args.png:
        out = pathlib.Path(args.png)
        out.mkdir(parents=True, exist_ok=True)
        MB.png(out / 'mod-settings.png', shots, scale=4)
        print(f"  pictures: {out / 'mod-settings.png'}")
    print('FAILED: ' + '; '.join(FAIL) if FAIL else 'all good')
    raise SystemExit(1 if FAIL else 0)
if __name__ == '__main__':
    main()
