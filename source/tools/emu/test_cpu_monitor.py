import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import json
import pathlib
import random
import re
import struct
import sys
from unicorn import UC_HOOK_CODE
from unicorn import m68k_const as mk
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import gen_cpu_monitor as G
import sprites
import test_lfo_plus as L
import test_multiline_browser as M
import os_file as T
TWEAKS = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13'
BASE = build.BASE
FAIL = L.FAIL
check = L.check
D, A = (L.D, L.A)
SAVED = L.SAVED
DTIM2, MMIO = (4228349964, 4228349952)
ISR_AUDIO, OUT_STAGE, VEC = (1074105438, 1074096058, 1073742588)
CFG_CTOR, ADDITEM, GENERIC, SLOT2 = (1073948454, 1074212070, 1073934646, 1073934728)
VIEWS_UP, PAGE_CTOR = (1090404728, 1074406064)
PUSH = (1074596212, 1073766616, 1074229262, 1074590268)
FONTS_INIT, BITMAP, TEXT, FILL = (1074691276, 1074200946, 1074207236, 1074204138)
G_ENC_STEP = 1074198330
KEY_STOCK, ENC_BASE, REDRAW, DTOR0, DTOR1 = (1074224956, 1074199440, 1074225282, 1074742218, 1074742406)
CAN, BUF, EVT = (2534408192, 2534412288, 2534416384)
SR_UI, SR_IRQ = (8192, 9728)

def rig(img, rt):
    r = L.Rig(img, rt)
    r.uc.mem_map(MMIO, 4096)
    r.uc.reg_write(mk.UC_M68K_REG_SR, SR_UI)
    return r

def cstr(r, a):
    return r.rd(a, 32).split(b'\x00')[0].decode(errors='replace')

def installable(t, tweak):
    bad = set(tweak['conflicts'])
    return t['id'] not in bad and tweak['id'] not in t.get('conflicts', []) and (not bad & set(t.get('requires', [])))

def writes_ok(stock, img, tweak, every, rt):
    check(all((stock[w['off']:w['off'] + len(w['old']) // 2] == bytes.fromhex(w['old']) for w in tweak['writes'])), f"octets d'origine des {len(tweak['writes'])} écritures")
    for mask in G.CAVES.values():
        size, ref, _, kept = sprites.MASKS[mask]
        same = stock[mask - BASE:mask - BASE + size] == stock[kept - BASE:kept - BASE + size]
        refs = [m.start() + BASE for m in re.finditer(re.escape(struct.pack('>I', mask)), stock)]
        check(same and refs == [ref] and (img[ref - BASE:ref - BASE + 4] == struct.pack('>I', kept)), f'masque {mask:#x} : identique au masque gardé {kept:#x}, seule référence {ref:#x}, redirigée')
    clash = []
    for t in every:
        if not installable(t, tweak):
            continue
        for v in t['writes']:
            a, b = (v['off'], v['off'] + len(v['old']) // 2)
            for w in tweak['writes']:
                c, d = (w['off'], w['off'] + len(w['old']) // 2)
                if a < d and c < b and ((v['off'], v['new']) != (w['off'], w['new'])):
                    clash.append(f"{t['id']}@{a + BASE:#x}")
    n = sum((1 for t in every if installable(t, tweak)))
    check(not clash, f"aucun autre tweak installable avec n'écrit autre chose sur ces octets ({n} tweaks) {clash[:4]}")
    inner = set()
    for addr, old, *_ in G.HOOKS:
        inner |= set(range(addr + 1, addr + len(old) // 2))
    tg = L.branch_targets(stock, BASE)
    for dest, data in rt:
        tg |= L.branch_targets(data, dest)
    hit = sorted((a for a in inner if a in tg and a & 1 == 0))
    check(not hit, f"aucun branchement ni constante de l'OS ou des charges utiles ne vise l'intérieur des instructions remplacées {[hex(a) for a in hit]}")
    for va, old, sym, _ in G.POINTERS:
        refs = [m.start() + BASE for m in re.finditer(re.escape(struct.pack('>I', va)), stock)]
        check(not refs, f"pointeur {va:#x} ({old:#x} -> {sym}) : aucune constante de l'OS ne vise cet emplacement")
    vec = [m.start() + BASE for m in re.finditer(re.escape(struct.pack('>I', ISR_AUDIO)), stock)]
    check(vec == [1074108012], f"l'interruption audio {ISR_AUDIO:#x} n'est rangée qu'en 0x4005966c {[hex(v) for v in vec]}")
    led = sorted((m.start() + BASE for m in re.finditer(re.escape(struct.pack('>I', 1074624072)), stock)))
    check(set(led) >= {va for va, old, *_ in G.POINTERS if old == 1074624072} and stock[1074624072 - BASE:1074624074 - BASE] == b'Nu', f'0x400d7648 est un rts ; ses emplacements : {[hex(v) for v in led]}, dont les 5 remplacés')
    syms = {k: int(v, 16) for k, v in tweak['symbols'].items()}
    lo = syms['cm_obj'] - BASE
    check(img[lo:lo + 32] == bytes(32) and img[syms['cm_vt'] - BASE:syms['cm_vt'] - BASE + 176] == bytes(176), "état à zéro dans l'image (page, mesures, copie de la vtable)")

def vector(img, rt, syms):
    r = rig(img, rt)
    r.w32(VEC, 0)
    r.uc.emu_start(1074108010, 1074108022, count=100)
    check(r.r32(VEC) == syms['cm_isr'], f'0x4005966a..0x40059676 range cm_isr ({r.r32(VEC):#x}) en {VEC:#x}')

class Model:

    def __init__(self):
        self.t0 = self.prev = self.busy = self.per = self.max = self.blk = self.halved = 0

    def block(self, t0, end):
        self.t0, self.blk = (t0, self.blk + 1)
        busy = end - t0 & L.M32
        if busy & 2147483648:
            return
        if self.prev:
            per = L.s32(t0 - self.prev & L.M32)
            if per > 0:
                self.busy = self.busy + busy & L.M32
                self.per = self.per + per & L.M32
                pct = (busy * 100 & L.M32) // per
                self.max = max(self.max, pct)
                if self.per & 4278190080:
                    self.halved += 1
                    self.per >>= 1
                    self.busy >>= 1
        self.prev = t0

    def pct(self):
        return (self.busy >> 8) * 100 // (self.per >> 8) if self.per >> 8 else 0

def measure(img, rt, syms):
    r = rig(img, rt)
    m = Model()
    seen = []
    r.stub(OUT_STAGE, lambda a: seen.append(a[:2]) or 0)
    count = [0]
    lo, hi = (syms['cm_isr'], syms['cm_isr'] + 192)
    r.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: count.__setitem__(0, count[0] + 1), begin=lo, end=hi)
    rnd = random.Random(61)
    trk0 = [65536 * (t + 1) + t for t in range(6)]
    for t_, v in enumerate(trk0):
        r.w32(syms['cm_trk'] + 4 * t_, v)
    halves = 0
    t, bad_regs, bad_isr, mism, worst = (4294836224, 0, 0, [], 0)
    n = 4000
    for k in range(n):
        if k in (1500, 2600):
            t = t + 50000000 & L.M32
        per = rnd.randint(85000, 95000)
        busy = rnd.choice((rnd.randint(5000, 60000), rnd.randint(60000, 90000), per + rnd.randint(0, 5000)))
        t0, end = (t, t + busy & L.M32)
        r.uc.mem_write(DTIM2, struct.pack('>I', t0))
        pre = {reg: 286331153 * (i + 1) & L.M32 for i, reg in enumerate(D[:8] + A[:7])}
        sp = L.STACK - 4
        for reg, v in pre.items():
            r.uc.reg_write(reg, v)
        r.uc.reg_write(A[7], sp)
        r.uc.emu_start(syms['cm_isr'], ISR_AUDIO, count=1000)
        bad_isr += any((r.uc.reg_read(reg) != v for reg, v in pre.items())) or r.uc.reg_read(A[7]) != sp or r.uc.reg_read(mk.UC_M68K_REG_PC) != ISR_AUDIO or (r.r32(syms['cm_t0']) != t0)
        r.uc.mem_write(DTIM2, struct.pack('>I', end))
        c0 = count[0]
        r.call(syms['cm_out'], 2432696320 + k, 2449473536 + 3 * k)
        worst = max(worst, count[0] - c0)
        regs_ok = all((r.uc.reg_read(reg) == 16843009 * (i + 1) for i, reg in enumerate(SAVED)))
        bad_regs += not regs_ok or seen[-1] != (2432696320 + k, 2449473536 + 3 * k)
        m.block(t0, end)
        got = (r.r32(syms['cm_busy']), r.r32(syms['cm_per']), r.r32(syms['cm_max']), r.r32(syms['cm_blk']), r.r32(syms['cm_prev']))
        want = (m.busy, m.per, m.max, m.blk, m.prev)
        if got != want or (k % 97 == 0 and r.call(syms['cm_pct']) != m.pct()):
            mism.append((k, got, want))
        t = t + per & L.M32
    check(not bad_isr, f"cm_isr : minuteur noté, interruption d'origine rejointe, d0-d7/a0-a6 et pile rendus ({n} blocs)")
    check(not bad_regs, f'cm_out : étage de sortie appelé avec les mêmes arguments, d2-d7/a2-a6 et pile rendus')
    check(not mism, f'sommes, divisions par 2, pire bloc et % = le modèle de Model-TG sur {n} blocs (pauses, minuteur qui reboucle ; CPU final {m.pct()} %, PEAK {m.max} %) {mism[:2]}')
    trk = [r.r32(syms['cm_trk'] + 4 * t_) for t_ in range(6)]
    want = trk0
    for _ in range(m.halved):
        want = [v >> 1 for v in want]
    check(m.halved and trk == want, f'cm_trk divisé par 2 avec cm_per ({m.halved} fois) {trk}')
    check(not r.bad, f'aucun accès hors mémoire {[hex(a) for a in r.bad[:4]]}')
    print(f'        coût : {worst} instructions par bloc au plus (cm_isr + cm_out, hors étage de sortie)')

def config(base, img, rt, syms):
    items = {}
    for name, im in (('origine', base), ('modifié', img)):
        r = rig(im, rt)
        adds = []
        r.stub(ADDITEM, lambda a: adds.append(a[:2]) or 0)
        obj = 2532311040
        r.call(CFG_CTOR, obj, check=f'constructeur de Device Config ({name})')
        items[name] = (r, adds, [r.rd(it, 84) for _, it in adds])
        check(not r.bad and (not r.asserts), f'{name} : aucun accès hors mémoire, aucune assertion')
    (_, a0, b0), (r, a1, b1) = (items['origine'], items['modifié'])
    check(len(a0) == 4 and len(a1) == 5 and (b1[:4] == b0) and all((m == 2532311040 for m, _ in a1)), f"les 4 lignes d'origine identiques, une 5e ajoutée au même menu ({len(a0)} -> {len(a1)})")
    w = struct.unpack('>21I', b1[4])
    menu_ok = all((r.r32(w[3 + 4 * i]) == 2532311040 for i in (1, 3)))
    want = [(GENERIC, syms['cm_lab']), (SLOT2, syms['cm_press']), (GENERIC, syms['cm_nop']), (SLOT2, syms['cm_nop'])]
    got = [(w[5 + 4 * i], w[6 + 4 * i]) for i in range(4)]
    check(got == want and menu_ok, "5e ligne : libellé cm_lab, appui cm_press, valeur et tour cm_nop ; gestionnaires GENERIC / SLOT2, le menu dans le stockage de l'appui et du tour")
    s = 2531262464
    r.uc.mem_write(s, bytes(16))
    r.call(syms['cm_lab'], regs={A[0]: s}, check='libellé')
    check(cstr(r, r.r32(s)) == 'CPU', f'libellé de la ligne (vraie FORMAT_STRING) : « {cstr(r, r.r32(s))} »')

def opened(img, rt, syms, stock):
    r = rig(img, rt)
    log = []
    for a in PUSH:
        r.stub(a, (lambda a: lambda x: log.append((a,) + x[:3]) or 2533359616)(a))
    r.w32(syms['cm_max'], 55)
    r.call(syms['cm_press'])
    check(r.r32(syms['cm_obj']) == 0 and (not log), 'vues pas prêtes (0x40fe4178 nul) : pas de page')
    r.w32(VIEWS_UP, 1)
    r.uc.reg_write(mk.UC_M68K_REG_SR, SR_IRQ)
    r.call(syms['cm_open'])
    check(r.r32(syms['cm_obj']) == 0 and (not log), "hors de l'interface (IPL 6) : pas de page")
    r.uc.reg_write(mk.UC_M68K_REG_SR, SR_UI)
    ctor = []
    r.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: ctor.append(r.r32(r.uc.reg_read(A[7]) + 4)), begin=PAGE_CTOR, end=PAGE_CTOR)
    r.call(syms['cm_press'], check='appui sur la ligne')
    page = r.r32(syms['cm_obj'])
    vt = syms['cm_vt']
    check(ctor == [page] and page and (r.r32(page) == vt + 8) and (r.r32(page + 4) == vt + 88), f'page {page:#x} construite par DrumSelect (0x400a22b0), vtables sur la copie (+8, +0x58)')
    copy, orig = (r.rd(vt, 176), stock[G.VT_SRC - BASE:G.VT_SRC - BASE + 176])
    new = {8: 'cm_dtor0', 12: 'cm_dtor1', 16: 'cm_key', 24: 'cm_render', 76: 'cm_enc', 96: 'cm_enc_th'}
    diff = {i for i in range(0, 176, 4) if copy[i:i + 4] != orig[i:i + 4]}
    check(diff == set(new) and all((struct.unpack_from('>I', copy, o)[0] == syms[s] for o, s in new.items())), "copie de la vtable : les 6 entrées remplacées, les autres d'origine")
    pres = [x for x in log if x[0] == 1074229262]
    push = [x for x in log if x[0] == 1074596212]
    check(len(pres) == 1 and len(push) == 1 and (push[0][1] == page) and (r.r32(push[0][2] + 12) == page) and (r.r32(push[0][2]) == 1074790596), 'poussée une fois (porteur de la référence sur la page) et présentée')
    check(r.r32(syms['cm_max']) == 0 and r.r32(syms['cm_last']) == r.r32(syms['cm_blk']), 'PEAK remis à zéro')
    n = len(log)
    r.call(syms['cm_press'])
    check(len(log) == n and r.r32(syms['cm_obj']) == page, 'second appui, page ouverte : rien')
    check(not r.bad and (not r.asserts), f'aucun accès hors mémoire, aucune assertion {[hex(a) for a in r.bad[:4]]}')
    return (r, page)

def drawing(r, page, syms, png):
    r.call(FONTS_INIT)
    r.call(BITMAP, CAN, 128, 64, BUF, BUF + 2048)
    texts = []

    def text(uc, addr, size, ud):
        sp = uc.reg_read(A[7])
        a = struct.unpack('>8I', uc.mem_read(sp + 4, 32))
        fmt = cstr(r, a[5])
        args = [cstr(r, a[6])] if fmt == '%s' else [L.s32(v) for v in a[6:6 + fmt.count('%d')]]
        texts.append((a[2], a[3], a[4], fmt % tuple(args)))
    r.uc.hook_add(UC_HOOK_CODE, text, begin=TEXT, end=TEXT)
    render = r.r32(r.r32(page) + 16)
    screens = []
    for busy, per, peak in ((0, 0, 0), (2293760, 16777216, 87), (8388608, 16777216, 100), (8388607, 8388608, 140)):
        r.w32(syms['cm_busy'], busy)
        r.w32(syms['cm_per'], per)
        r.w32(syms['cm_max'], peak)
        cpu = (busy >> 8) * 100 // (per >> 8) if per >> 8 else 0
        r.uc.mem_write(BUF, bytes(2048))
        texts.clear()
        r.call(render, page, CAN, check=f'dessin CPU {cpu} %, PEAK {peak} %')
        buf = r.rd(BUF, 1024)
        px = [[struct.unpack('>I', buf[8 * x + 4 * (y // 32):8 * x + 4 * (y // 32) + 4])[0] >> 31 - y % 32 & 1 for x in range(128)] for y in range(64)]
        screens.append(px)
        want = [(2, 52, 16, 'CPU'), (125, 52, 20, f'{cpu}%'), (2, 24, 16, 'PEAK'), (125, 24, 20, f'{peak}%')]

        def fill(y):
            row = [px[yy][3:125] for yy in (y + 1, y + 2, y + 3)]
            n = sum(row[1])
            return n if all((r_ == [1] * n + [0] * (122 - n) for r_ in row)) else None

        def frame(y):
            return all((px[y][x] and px[y + 4][x] for x in range(2, 126))) and all((px[yy][2] and px[yy][125] for yy in range(y, y + 5)))
        bars = (fill(45), fill(17))
        exp = (121 * min(cpu, 100) // 100, 121 * min(peak, 100) // 100)
        check(texts == want and bars == exp and frame(45) and frame(17), f'CPU {cpu} %, PEAK {peak} % : textes {[t[3] for t in texts]}, barres {bars} px (attendu {exp})')
    r.w32(syms['cm_pg'], 1)
    per = 16777216
    for trk, busy in (([0] * 6, 0), ([65536, 131072, 349525, 4096, 1572864, 0], 4194304), ([3145728] * 6, 15728640)):
        for t, v in enumerate(trk):
            r.w32(syms['cm_trk'] + 4 * t, v)
        r.w32(syms['cm_busy'], busy)
        r.w32(syms['cm_per'], per)

        def p10(v):
            n = (v >> 8) * 1000 // (per >> 8)
            return f'{n // 10}.{n % 10}%'
        want = []
        for t in range(6):
            col, row = divmod(t, 3)
            y = 54 - 10 * row
            want += [((2, 68)[col], y, 16, f'T{t + 1}'), ((60, 125)[col], y, 20, p10(trk[t]))]
        tot = sum(trk)
        for y, lab, v in ((22, 'TRACKS', tot), (12, 'OTHER', max(busy - tot, 0)), (2, 'TOTAL', busy)):
            want += [(2, y, 16, lab), (125, y, 20, p10(v))]
        r.uc.mem_write(BUF, bytes(2048))
        texts.clear()
        r.call(render, page, CAN, check='dessin, page des pistes')
        buf = r.rd(BUF, 1024)
        screens.append([[struct.unpack('>I', buf[8 * x + 4 * (y // 32):8 * x + 4 * (y // 32) + 4])[0] >> 31 - y % 32 & 1 for x in range(128)] for y in range(64)])
        check(texts == want, f"page des pistes : {' '.join((t[3] for t in texts))}")
    r.w32(syms['cm_pg'], 0)
    check(not r.bad, 'dessin : aucun accès hors mémoire')
    if png:
        M.png(png, screens)
        print(f'        écrans : {png}')

def keys(r, page, syms):
    closed, stock_keys, base = ([], [], [])
    close_fn = r.r32(r.r32(page) + 40)
    r.stub(close_fn, lambda a: closed.append(a[0]) or 0)
    r.stub(KEY_STOCK, lambda a: stock_keys.append(a[:2]) or 7)
    r.stub(ENC_BASE, lambda a: base.append(a[:2]) or 9)
    key = r.r32(r.r32(page) + 8)

    def event(code, flags):
        r.w32(EVT + 12, code)
        r.w32(EVT + 16, flags)
        return EVT
    d0 = r.call(key, page, event(12, 16), check='Return')
    check(closed == [page] and d0 == 1 and (not stock_keys), 'Return (bit 4) : la page se ferme, touche prise')
    d0 = r.call(key, page, event(12, 1), check='Return sans bit 4')
    check(closed == [page] and d0 == 1 and (not stock_keys), 'Return sans le bit 4 : pas fermée, touche prise')
    d0 = r.call(key, page, event(5, 1), check='autre touche')
    check(stock_keys == [(page, EVT)] and d0 == 7 and (closed == [page]), "autre touche : l'aiguillage de la vue (0x40075f3c), sa réponse rendue")
    enc = r.r32(r.r32(page) + 68)
    th = r.r32(r.r32(page + 4) + 8)
    check(enc == syms['cm_enc'] and th == syms['cm_enc_th'], 'molette : cm_enc (+0x4c), relais cm_enc_th (+0x60)')
    d0 = r.call(enc, page, event(1, 0), check='DATA')
    check(d0 == 1 and (not base), "DATA : prise, rien d'autre (la machine de la piste ne change pas)")
    steps, redraw, seq = ([0], [], [])
    r.stub(G_ENC_STEP, lambda a: seq.append(a[:3]) or steps[0])
    r.stub(REDRAW, lambda a: redraw.append(a[0]) or 0)
    got = []
    for st in (1, 3, 0, -1, -2, 2):
        steps[0] = st & L.M32
        d0 = r.call(enc, page, event(1, 0), check=f'DATA {st:+d}')
        got.append((d0, r.r32(syms['cm_pg']), len(redraw)))
    check(got == [(1, 1, 1), (1, 1, 1), (1, 1, 1), (1, 0, 2), (1, 0, 2), (1, 1, 3)] and set(redraw) == {page} and all((a == (EVT, 1, 8) for a in seq)) and (not base), f'DATA à droite : page des pistes, à gauche : CPU et PEAK, redessinée seulement au changement {got}')
    r.stub(G_ENC_STEP, None)
    r.stub(REDRAW, None)
    r.w32(syms['cm_pg'], 1)
    r.w32(syms['cm_obj'], 0)
    r.call(syms['cm_press'], 0)
    check(r.r32(syms['cm_pg']) == 0, 'un appui sur la ligne CPU rouvre la page CPU et PEAK')
    r.w32(syms['cm_obj'], page)
    d0 = r.call(enc, page, event(3, 0), check='autre potard')
    check(base == [(page + 4, EVT)] and d0 == 9, 'autre potard : la base (0x4006fb90) avec this + 4')
    d0 = r.call(th, page + 4, event(1, 0), check='relais, DATA')
    d0b = r.call(th, page + 4, event(2, 0), check='relais, autre potard')
    check(d0 == 1 and d0b == 9 and (base == [(page + 4, EVT)] * 2), 'par le relais : mêmes réponses, base avec this + 4')

def dtors(r, page, syms):
    got = []
    r.stub(DTOR0, lambda a: got.append((0,) + a[:2]) or 0)
    r.stub(DTOR1, lambda a: got.append((1,) + a[:2]) or 0)
    for k, fn in ((0, r.r32(r.r32(page))), (1, r.r32(r.r32(page) + 4))):
        r.w32(syms['cm_obj'], page)
        r.call(fn, page, 4660)
        check(r.r32(syms['cm_obj']) == 0 and got[-1] == (k, page, 4660), f'destructeur {k} : page oubliée, puis {(DTOR0, DTOR1)[k]:#x} avec les mêmes arguments')

def clock(r, page, syms):
    asked = []
    r.stub(REDRAW, lambda a: asked.append(a[0]) or 0)
    r.w32(syms['cm_obj'], 0)
    r.w32(syms['cm_last'], 0)
    r.w32(syms['cm_blk'], 5000)
    r.call(syms['cm_led'], 1, check='horloge sans page')
    check(not asked, 'page fermée : rien')
    r.w32(syms['cm_obj'], page)
    seq = []
    for blk in range(0, 3001, 50):
        r.w32(syms['cm_blk'], blk)
        r.call(syms['cm_led'], 1, check=f'horloge, bloc {blk}')
        seq += [blk] if asked else []
        asked.clear()
    check(seq == [750, 1500, 2250, 3000], f'page ouverte : un dessin toutes les 750 blocs {seq}')
    r.uc.reg_write(mk.UC_M68K_REG_SR, SR_IRQ)
    r.w32(syms['cm_blk'], 9000)
    r.call(syms['cm_led'], 1)
    check(not asked, 'à IPL 6 : rien')
    r.uc.reg_write(mk.UC_M68K_REG_SR, SR_UI)

def tracks(engines, setup, names, syms):
    VS, VE = (1074429334, 1074429496)
    outs, per_track = ([], None)
    for k, e in enumerate(engines()):
        try:
            e.uc.mem_map(MMIO, 4096)
        except Exception:
            pass
        n = [0]
        cur, marks = ([None], [0] * 6)

        def count(uc, a, s_, u):
            n[0] += 1
            uc.mem_write(DTIM2, struct.pack('>I', n[0]))
            if a == VS:
                cur[0] = (uc.reg_read(D[2]), n[0])
            elif a == VE and cur[0]:
                t, n0 = cur[0]
                marks[t] += n[0] - n0
        e.uc.hook_add(UC_HOOK_CODE, count)
        setup(e)
        if k:
            for t in range(6):
                e.uc.mem_write(syms['cm_trk'] + 4 * t, bytes(4))
        outs.append([e.block(63 if b in (0, 5) else 0) for b in range(12)])
        check(not e.unmapped, f"{('origine', 'modifié')[k]} : aucun accès hors mémoire {e.unmapped[:3]}")
        if k:
            per_track = ([struct.unpack('>I', e.uc.mem_read(syms['cm_trk'] + 4 * t, 4))[0] for t in range(6)], marks)
    same = all(((a == b).all() for a, b in zip(*outs)))
    check(same, 'les 6 pistes rendent les mêmes échantillons sans et avec le tweak (12 blocs, deux trigs)')
    trk, marks = per_track
    check(trk == marks and all(trk), f'cm_trk = les instructions de chaque tour de piste {trk}')
    print('        par piste (instructions sur 12 blocs) : ' + ', '.join((f'{m} {v}' for m, v in zip(names, trk))))

def stock_tracks(base, img, syms):
    import mcengine as E
    machines = ('KICK', 'SNARE', 'METAL', 'PERC', 'TONE', 'CHORD')
    extra = [(m, sprites.MASKS[m][0]) for m in G.CAVES.values()]

    def setup(e):
        for t, m in enumerate(machines):
            e.machine_defaults(t, m)
            e.set(t, decay=60 + 10 * t)
    tracks(lambda: (E.Engine(im, extra_code=extra) for im in (base, img)), setup, machines, syms)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks appliqués avec')
    ap.add_argument('--syntakt', help='Syntakt_OS1.42.syx, pour les moteurs du Syntakt')
    ap.add_argument('--png', help='écrans de la page (PNG)')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in TWEAKS.glob('[0-9]*.json')}
    tweak = json.loads((TWEAKS / '61-cpu-monitor.json').read_text(encoding='utf-8'))
    every = [json.loads(f.read_text(encoding='utf-8')) for i, f in files.items() if i != tweak['id']]
    others = [json.loads(files[i].read_text(encoding='utf-8')) for i in args.others.split(',') if i]
    build.check_conflicts(others + [tweak])
    pl, _ = build.build_payload(others, stock, args.syntakt)
    base = build.apply_writes(stock, sorted(others, key=lambda t: t['order']))[0] + pl
    img = build.apply_writes(stock, sorted(others + [tweak], key=lambda t: t['order']))[0] + pl
    rt = []
    if any((t.get('append') for t in others)):
        import os_dsp
        st = os_dsp.dsp_image(args.syntakt) if args.syntakt else None
        for t in sorted((t for t in others if t.get('append')), key=lambda t: t['order']):
            rt.append((int(t['append']['dest'], 16), build.payload_runtime(t, stock, st)))
    syms = {k: int(v, 16) for k, v in tweak['symbols'].items()}
    print(f"firmware : {', '.join((t['id'] for t in sorted(others + [tweak], key=lambda t: t['order'])))}")
    print('0. écritures')
    writes_ok(stock, img, tweak, every, rt)
    print('1. vecteur')
    vector(img, rt, syms)
    print('2. mesure')
    measure(img, rt, syms)
    print('3. Device Config')
    config(base, img, rt, syms)
    print('4. page')
    r, page = opened(img, rt, syms, stock)
    print('5. dessin')
    drawing(r, page, syms, args.png)
    print('6. touches et molette')
    keys(r, page, syms)
    print('7. destructeurs')
    dtors(r, page, syms)
    print('8. horloge')
    clock(r, page, syms)
    print('9. part de chaque piste')
    stock_tracks(base, img, syms)
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
