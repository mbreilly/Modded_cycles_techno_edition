import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import json
import pathlib
import random
import re
import struct
import sys
import tempfile
from unicorn import Uc, UC_ARCH_M68K, UC_MODE_BIG_ENDIAN, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED, UC_HOOK_MEM_WRITE
from unicorn import m68k_const as mk
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import emac
import lfo_common as G
import sprites
import os_file as T
TWEAKS = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13'
TWEAK = TWEAKS / '60-lfo-plus.json'
BASE = build.BASE
M32 = 4294967295
FAIL = []
STOP, STACK = (2667577344, 2650800128)
FAKE = 2449473536
THIS, TRACKOBJ, FAKEVT, SOUND, SOUND2, REC = (FAKE + 4096 * i for i in range(1, 7))
VIEWOBJ, EVT, BMP, PROJ, SEQ, FCODE = (FAKE + 4096 * i for i in range(7, 13))
TGT, ARG = (2432696320, 2432700416)
PSRC, ROWS, PDST, HEAP = (2466250752, 2483027968, 2499805184, 2516582400)
OBJ, SMOOTH, TEMPO = (2147487756, 1074103412, 1075090192)
SITE, SITE_END = (1074108346, 1074108364)
LFO_ST, RNG = (1090381880, 1075090204)
ID2K, PLK_K, PLK_SAVE, PLK_LOAD = (1074111720, 1074113050, 1074116956, 1074116454)
SND_SAVE2, SND_SAVE1, SND_LOAD, SND_INIT = (1074114464, 1074114644, 1074114252, 1074141286)
K2ID, KTAB = (1074112146, 1074111092)
CUR_PROJ, PROJ_SEQ, SEL_TRACK, NEEDS_REDRAW = (1074591846, 1073802128, 1073816594, 1074225282)
FILL_RECT, TEXT, FONT = (1074204138, 1074207236, 1089082580)
ORIG_GET, ORIG_SET, ORIG_KEY, ORIG_DRAW, VIEW_CTOR = (1073786400, 1073789562, 1073892998, 1074013946, 1073895320)
P_GET, P_SET, P_DELTA, P_KEY, P_DRAW = (1074778448, 1074778512, 1074778440, 1074796260, 1074796268)
ACC_VT = 1074778420
MALLOC, FREE, ASSERT = (1074266212, 1074266730, 1074567804)
EMAC_RANGES = ((1074103412, 1074103552), (1074327808, 1074339152))
D = [getattr(mk, f'UC_M68K_REG_D{i}') for i in range(8)]
A = [getattr(mk, f'UC_M68K_REG_A{i}') for i in range(8)]
SAVED = D[2:8] + A[2:7]
OWN = {29: 0, 30: 1, 33: 2, 32: 3, 36: 4}
DEFAULTS = [28672, 1024, 0, 0, 16384]
ST = {2: G.SCR + 192, 3: G.SCR + 384, 4: G.SCR + 576}

def check(ok, msg):
    print(f"  {('ok   ' if ok else 'ECHEC')} {msg}", flush=True)
    if not ok:
        FAIL.append(msg)

def s16(v):
    return v - 65536 if v & 32768 else v

def s32(v):
    return v - (1 << 32) if v & 2147483648 else v

class Rig:

    def __init__(self, img, runtimes=()):
        uc = self.uc = Uc(UC_ARCH_M68K, UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(mk.UC_CPU_M68K_ANY)
        uc.mem_map(1073741824, 37748736)
        uc.mem_map(1111490560, 96468992)
        uc.mem_map(2147483648, 131072)
        uc.mem_map(2415919104, 268435456)
        uc.mem_write(BASE, img)
        for dest, data in runtimes:
            uc.mem_write(dest, data)
        uc.mem_write(STOP, b'NqNq')
        self.bad, self.asserts, self.fn, self.log, self.heap, self.wlog = ([], [], {}, [], HEAP, None)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda u, a, addr, s, v, d: self.bad.append(addr) or False)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._write)
        with tempfile.NamedTemporaryFile(suffix='.bin') as f:
            f.write(img)
            f.flush()
            ins = {}
            for lo, hi in EMAC_RANGES:
                ins.update(emac.disasm(f.name, BASE, lo, hi))
        self.emac = emac.EMAC(uc)
        self.emac.install(ins)
        self.emac.macsr = 32
        self.stub(ASSERT, lambda a: self.asserts.append(a) or 0)
        self.stub(MALLOC, self._malloc)
        self.stub(FREE, lambda a: 0)
        self.call(1073742940)
        self.call(KTAB)
        self.rng0 = bytes(uc.mem_read(RNG, 8))

    def _write(self, uc, access, addr, size, value, _):
        if self.wlog is not None and (not STACK - 8192 <= addr < STACK + 256):
            self.wlog.add(addr)

    def _malloc(self, a):
        p, self.heap = (self.heap, self.heap + (a[0] + 15 & ~15))
        return p

    def stub(self, addr, fn):
        if addr not in self.fn:
            self.uc.hook_add(UC_HOOK_CODE, self._stub, begin=addr, end=addr)
        self.fn[addr] = fn

    def _stub(self, uc, addr, size, _):
        fn = self.fn.get(addr)
        if fn is None:
            return
        sp = uc.reg_read(A[7])
        r = fn(struct.unpack('>6I', uc.mem_read(sp + 4, 24)))
        uc.reg_write(D[0], (r or 0) & M32)
        uc.reg_write(mk.UC_M68K_REG_PC, self.r32(sp))
        uc.reg_write(A[7], sp + 4)

    def logged(self, name, ret=0):
        return lambda a: self.log.append((name,) + a) or ret

    def r32(self, a):
        return struct.unpack('>I', self.uc.mem_read(a, 4))[0]

    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack('>I', v & M32))

    def r16(self, a):
        return struct.unpack('>H', self.uc.mem_read(a, 2))[0]

    def w16(self, a, v):
        self.uc.mem_write(a, struct.pack('>H', v & 65535))

    def r8(self, a):
        return self.uc.mem_read(a, 1)[0]

    def w8(self, a, v):
        self.uc.mem_write(a, bytes([v & 255]))

    def rd(self, a, n):
        return bytes(self.uc.mem_read(a, n))

    def call(self, fn, *args, regs=None, check=None):
        sp = STACK - 4 * (len(args) + 1)
        self.uc.mem_write(sp, struct.pack('>I', STOP) + b''.join((struct.pack('>I', x & M32) for x in args)))
        pre = {r: 16843009 * (i + 1) for i, r in enumerate(SAVED)}
        pre.update(regs or {})
        for r, v in pre.items():
            self.uc.reg_write(r, v)
        self.uc.reg_write(A[7], sp)
        self.uc.emu_start(fn, STOP, count=50000000)
        if check:
            kept = all((self.uc.reg_read(r) == pre[r] for r in SAVED)) and self.uc.reg_read(A[7]) == sp + 4
            if not kept:
                check_fail = f'{check} : registres d2-d7/a2-a6 ou pile pas rendus'
                print(f'  ECHEC {check_fail}')
                FAIL.append(check_fail)
        return self.uc.reg_read(D[0])

    def block(self, tg, tempo, mask, smooth=True):
        self.uc.mem_write(TGT, tg)
        if smooth:
            self.call(SMOOTH, TGT)
        else:
            self.uc.mem_write(OBJ, tg)
        self.w32(ARG, TGT)
        self.w32(ARG + 4, mask)
        self.w32(TEMPO, tempo)
        pre = {r: 16843009 * (i + 1) for i, r in enumerate(SAVED)}
        pre[A[2]], pre[A[3]] = (OBJ, ARG)
        for r, v in pre.items():
            self.uc.reg_write(r, v)
        sp = STACK - 64
        self.uc.reg_write(A[7], sp)
        self.uc.emu_start(SITE, SITE_END, count=50000000)
        return all((self.uc.reg_read(r) == pre[r] for r in SAVED)) and self.uc.reg_read(A[7]) == sp - 12

    def counted(self, fn):
        n = [0]
        h = self.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: n.__setitem__(0, n[0] + 1))
        r = fn()
        self.uc.hook_del(h)
        return (r, n[0])

    def reset_lfo(self, syms=None):
        self.uc.mem_write(LFO_ST, bytes(192))
        self.uc.mem_write(RNG, self.rng0)
        if syms:
            self.w8(syms['ready'], 0)

def lfo(spd=28672, mult=4, fade=16384, dest=0, wave=0, sph=0, mode=0, dep=16384):
    return dict(spd=spd, mult=mult, fade=fade, dest=dest, wave=wave, sph=sph, mode=mode, dep=dep)

def tracks(lfo1, lfo2=None, base=None):
    b = bytearray(14 + 7 * 66)
    for t in range(6):
        p = 14 + 66 * t
        for k, v in (base or {}).items():
            struct.pack_into('>H', b, p + 2 * k, v)
        L = lfo1[t]
        words = (L['spd'], L['mult'] << 8, L['fade'], (L['dest'] & 255) << 8, L['wave'] << 8, L['sph'], L['mode'] << 8, L['dep'])
        struct.pack_into('>8H', b, p + 2, *words)
        if lfo2:
            M = lfo2[t]
            struct.pack_into('>5H', b, p + 56, M['spd'], M['mult'] << 8, M['wave'] << 8, (M['dest'] & 255) << 8, M['dep'])
    return bytes(b)

def table34(l3, l4):
    return b''.join((struct.pack('>5H', M['spd'], M['mult'] << 8, M['wave'] << 8, (M['dest'] & 255) << 8, M['dep']) for M in l3 + l4))

def words(r, t, ks):
    return [s16(r.r16(OBJ + 14 + 66 * t + 2 * k)) for k in ks]

def masks_schedule(seed, n):
    rnd = random.Random(seed)
    return [sum((1 << t for t in range(6) if rnd.random() < 1 / 40)) for _ in range(n)]

def branch_targets(code, base):
    out = set()
    for i in range(0, len(code) - 1, 2):
        op = code[i] << 8 | code[i + 1]
        if op >> 12 == 6:
            d8 = op & 255
            if d8 == 0 and i + 4 <= len(code):
                out.add(base + i + 2 + s16(code[i + 2] << 8 | code[i + 3]))
            elif d8 == 255 and i + 6 <= len(code):
                out.add(base + i + 2 + s32(int.from_bytes(code[i + 2:i + 6], 'big')))
            else:
                out.add(base + i + 2 + (d8 - 256 if d8 & 128 else d8))
    for i in range(0, len(code) - 3):
        out.add(int.from_bytes(code[i:i + 4], 'big'))
    return out

def writes_ok(stock, img, tweak, every, runtimes):
    syms = {k: int(v, 16) for k, v in tweak['symbols'].items()}
    for w in tweak['writes']:
        o, old = (w['off'], bytes.fromhex(w['old']))
        if stock[o:o + len(old)] != old:
            check(False, f"octets d'origine en {o + BASE:#x}")
    check(all((stock[w['off']:w['off'] + len(w['old']) // 2] == bytes.fromhex(w['old']) for w in tweak['writes'])), f"octets d'origine des {len(tweak['writes'])} écritures")
    used = sorted({m for m in G.MASKS for w in tweak['writes'] if w['off'] + BASE == m})
    for mask in used:
        size, ref, _, kept = sprites.MASKS[mask]
        same = stock[mask - BASE:mask - BASE + size] == stock[kept - BASE:kept - BASE + size]
        refs = [m.start() + BASE for m in re.finditer(re.escape(struct.pack('>I', mask)), stock)]
        check(same and refs == [ref] and (img[ref - BASE:ref - BASE + 4] == struct.pack('>I', kept)), f'masque {mask:#x} : identique au masque gardé {kept:#x}, seule référence {ref:#x}, redirigée')
    clash = []
    for t in every:
        for v in t['writes']:
            a, b = (v['off'], v['off'] + len(v['old']) // 2)
            for w in tweak['writes']:
                c, d = (w['off'], w['off'] + len(w['old']) // 2)
                if a < d and c < b and ((v['off'], v['new']) != (w['off'], w['new'])):
                    clash.append(f"{t['id']}@{a + BASE:#x}")
    check(not clash, f"aucun autre tweak n'écrit autre chose sur ces octets ({len(every)} tweaks) {clash[:4]}")
    inner = set()
    for addr, old, *_ in G.HOOKS:
        n = len(old) // 2
        first = {1074117062: 4, 1073791296: 4, 1074111722: 4, 1074113058: 4, 1073896976: 4, 1074632696: 4, 1074141410: 2}.get(addr, n)
        inner |= {addr + first} if first < n else set()
        inner |= set(range(addr + 1, addr + n)) - {addr + first}
    tg = branch_targets(stock, BASE)
    for dest, data in runtimes:
        tg |= branch_targets(data, dest)
    hit = sorted((a for a in inner if a in tg and a & 1 == 0))
    check(not hit, f"aucun branchement ni constante de l'OS ou des charges utiles ne vise l'intérieur des instructions remplacées {[hex(a) for a in hit]}")
    bss_end = int.from_bytes(stock[1073743042 - BASE:1073743046 - BASE], 'big')
    dma = int.from_bytes(stock[1074100120 - BASE:1074100124 - BASE], 'big')
    lo, hi = (G.SCR, G.SCR + G.SCR_SIZE)
    check(bss_end == 1110671536 and dma == 1244921856 and (bss_end <= lo) and (hi <= dma & 4160749567), f'mémoire de travail {lo:#x}..{hi:#x} entre la fin du BSS ({bss_end:#x}, 0x400004c2) et les tampons DMA ({dma:#x} = {dma & 4160749567:#x}, 0x40057798)')
    hole = (1110671537, 1110704128)

    def refs_in(data):
        n = 0
        for i in range(0, len(data) - 3):
            v = int.from_bytes(data[i:i + 4], 'big') & 4160749567
            if hole[0] <= v < hole[1] and i & 1 == 0:
                n += 1
        return n
    own = sum((refs_in(bytes.fromhex(w['new'])) for w in tweak['writes']))
    others = sum((refs_in(bytes.fromhex(w['new'])) for t in every for w in t['writes']))
    pay = 0
    for t in every:
        ap_ = t.get('append') or {}
        pay += sum((refs_in(bytes.fromhex(part['hex'])) for part in ap_.get('parts', []) if 'hex' in part))
        pay += sum((refs_in(bytes.fromhex(new)) for _, _, new in ap_.get('reloc', [])))
    found = (refs_in(stock), others, pay)
    check(found == (0, 0, 0) and own > 0, f"aucune adresse de {hole[0] - 1:#x}..{hole[1]:#x} (ni de sa vue sans cache) dans l'OS, les écritures des autres tweaks et le code et les relocalisations de leurs charges utiles {found} ; {own} dans ce tweak")
    lo34 = syms['lfo34'] - BASE
    check(img[syms['view'] - BASE:syms['view'] - BASE + 7] == bytes(7) and img[lo34:lo34 + 120] == struct.pack('>5H', *DEFAULTS) * 12, "variables de la page à zéro, LFO 3/4 aux défauts dans l'image (rechargée à chaque démarrage)")

def audio_identity(base_img, img, rt, syms):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    rnd = random.Random(1)
    sched = masks_schedule(11, 600)
    scr0 = P.rd(G.SCR, G.SCR_SIZE)
    k31 = {OBJ + 14 + 66 * t + 62 + i for t in range(6) for i in (0, 1)}
    same, regs, writes, n_moving = (True, True, True, set())
    for blk in range(600):
        if blk % 100 == 0:
            l1 = [lfo(rnd.randrange(32513), rnd.randrange(24), rnd.randrange(32513), rnd.randrange(33), rnd.randrange(7), rnd.randrange(32513), rnd.randrange(5), rnd.randrange(32513)) for _ in range(6)]
            l2 = [lfo(rnd.randrange(32513), rnd.randrange(24), 0, 0, rnd.randrange(7), 0, 0, rnd.randrange(32513)) for _ in range(6)] if blk % 200 else None
            base = {k: rnd.randrange(32513) for k in list(range(9, 23)) + [23, 24, 25]}
            tg = tracks(l1, l2, base)
        tempo = 14400 if blk < 300 else 9000
        out = []
        for r in (S, P):
            r.wlog = set()
            ok = r.block(tg, tempo, sched[blk])
            out.append((r.rd(OBJ, 476), r.rd(LFO_ST, 192), r.rd(RNG, 8), frozenset(r.wlog)))
            r.wlog = None
            regs &= ok
        same &= out[0][:3] == out[1][:3]
        writes &= out[1][3] - out[0][3] <= k31 and (not out[0][3] - out[1][3])
        n_moving.add(out[1][0])
    check(same and len(n_moving) > 300, f'600 blocs : mots des pistes, état des LFO, générateur = origine ({len(n_moving)} états des mots différents)')
    check(writes, "mêmes adresses écrites que l'origine (hors pile), plus le mot k = 31 des 6 pistes (recopié brut des cibles, même valeur ici)")
    check(regs, 'registres d2-d7/a2-a6 et pile rendus')
    check(P.rd(G.SCR, G.SCR_SIZE) == scr0 and P.r8(syms['ready']) == 0, 'mémoire de travail pas touchée')
    check(not (S.bad or P.bad or S.asserts or P.asserts), "aucun accès hors mémoire, aucune assertion de l'OS")

def run(r, tg, sched, ks, n, syms=None, l34=None, after=None):
    out = []
    for blk in range(n):
        if l34 is not None:
            r.uc.mem_write(syms['lfo34'], l34)
        ok = r.block(tg, 14400, sched[blk], smooth=False)
        out.append([words(r, t, ks) for t in range(6)])
        if after:
            after(blk)
        if not ok:
            check(False, "registres ou pile pas rendus par l'appel des LFO")
            break
    return out

def reference(S, cfg, common, base, sched, k, n):
    S.reset_lfo()
    l1 = [dict(c, fade=common[t]['fade'], sph=common[t]['sph'], mode=common[t]['mode']) for t, c in enumerate(cfg)]
    out = run(S, tracks(l1, None, base), sched, [k], n)
    return [[o[t][0] for t in range(6)] for o in out]

def audio_extra(base_img, img, rt, syms):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    base = {k: 16384 for k in range(9, 23)}
    n = 400
    for seed in (2, 3, 4):
        rnd = random.Random(seed)
        common = [dict(fade=rnd.choice((16384, 16384, 12288, 22528)), sph=rnd.randrange(32513), mode=(t + seed) % 5) for t in range(6)]
        sets = {}
        for i, (name, dest) in enumerate((('LFO1', 14), ('LFO2', 11), ('LFO3', 12), ('LFO4', 13))):
            sets[name] = [lfo(spd=rnd.randrange(17408, 32513), mult=(3 * t + 5 * i + seed) % 24, wave=(t + 2 * i + seed) % 7, dest=dest, dep=rnd.choice((rnd.randrange(32513), 32512, 0))) for t in range(6)]
        l1 = [dict(sets['LFO1'][t], **common[t]) for t in range(6)]
        sched = masks_schedule(seed, n)
        P.reset_lfo(syms)
        got = run(P, tracks(l1, sets['LFO2'], base), sched, [11, 12, 13, 14], n, syms, table34(sets['LFO3'], sets['LFO4']))
        for i, (name, k) in enumerate((('LFO2', 11), ('LFO3', 12), ('LFO4', 13), ('LFO1', 14))):
            ref = reference(S, sets[name], common, base, sched, k, n)
            mine = [[got[b][t][i] for t in range(6)] for b in range(n)]
            keep = [t for t in range(6) if sets[name][t]['wave'] != 6]
            rnd_t = [t for t in range(6) if t not in keep]
            same = all(([mine[b][t] for t in keep] == [ref[b][t] for t in keep] for b in range(n)))
            moving = len({tuple(m) for m in mine})
            waves = sorted({sets[name][t]['wave'] for t in range(6)})
            mults = sorted({sets[name][t]['mult'] for t in range(6)})
            rnd_ok = all((len({mine[b][t] for b in range(n)}) > 2 for t in rnd_t))
            check(same and moving > 50 and rnd_ok, f"tirage {seed}, {name} = fonction des LFO de l'OS réglée pareil, {n} blocs, pistes {keep} (formes {waves}, mult {mults}, modes {[c['mode'] for c in common]}) ; {moving} sorties" + (f' ; RND pistes {rnd_t} : valeurs au hasard (tirage commun, pas comparées)' if rnd_t else ''))
    check(not (S.bad or P.bad or S.asserts or P.asserts), "aucun accès hors mémoire, aucune assertion de l'OS")
    rules(S, P, base, syms)

def rules(S, P, base, syms):
    n = 200
    sched = masks_schedule(7, n)
    common = [dict(fade=16384, sph=2048 * t, mode=0) for t in range(6)]
    l1 = [lfo(spd=20480 + 1024 * t, mult=2 + t, wave=t % 6, dest=14, dep=26624, **common[t]) for t in range(6)]
    none = [lfo() for _ in range(6)]
    ref1 = reference(S, [dict(c) for c in l1], common, base, sched, 14, n)
    l2 = [lfo(spd=24576, mult=5, wave=1, dest=14, dep=32512) for _ in range(6)]
    P.reset_lfo(syms)
    got = run(P, tracks(l1, l2, base), sched, [11, 14], n, syms, table34(none, none))
    check([[g[t][1] for t in range(6)] for g in got] == ref1 and all((g[t][0] == 16384 for g in got for t in range(6))), 'LFO 2 sur la destination de LFO 1 : ignoré (seul LFO 1 la module)')
    l2 = [lfo(spd=24576, mult=5, wave=1, dest=40, dep=32512) for _ in range(6)]
    P.reset_lfo(syms)
    S.reset_lfo()
    allk = list(range(33))
    got = run(P, tracks(l1, l2, base), sched, allk, n, syms, table34(none, none))
    ref = run(S, tracks(l1, l2, base), sched, allk, n)
    check(got == ref, "LFO 2 sur une destination > 32 : les 33 mots des pistes = l'OS sans le mod")
    q = []

    def grab(blk):
        q.append([(s32(P.r32(ST[2] + 32 * t + 20)), s32(P.r32(ST[3] + 32 * t + 20))) for t in range(6)])
    l2 = [lfo(spd=26624, mult=3, wave=t % 6, dest=11, dep=32512 if t % 2 else 0) for t in range(6)]
    l3 = [lfo(spd=29696, mult=7, wave=(t + 3) % 6, dest=11, dep=30720) for t in range(6)]
    b2 = {**base, 11: 28672}
    P.reset_lfo(syms)
    got = run(P, tracks(l1, l2, b2), sched, [11], n, syms, table34(l3, none), after=grab)
    exp = [[min(max(min(max(28672 + a, 0), 32512) + c, 0), 32512) for a, c in q[b]] for b in range(n)]
    sat = sum((v in (0, 32512) for b in range(n) for v in exp[b]))
    check([[g[t][0] for t in range(6)] for g in got] == exp and sat > 0, f'LFO 2 et LFO 3 sur la même destination : mot = borne(borne(base + q2) + q3), 0..0x7f00 ({sat} butées)')
    q.clear()
    l2 = [lfo(spd=28672, mult=6, wave=0, dest=1, dep=32512) for _ in range(6)]
    P.reset_lfo(syms)
    got = run(P, tracks(l1, l2, base), sched, [1, 14], n, syms, table34(none, none), after=grab)
    exp = [[min(max(l1[t]['spd'] + q[b][t][0], 0), 32512) for t in range(6)] for b in range(n)]
    diff = sum((got[b][t][1] != ref1[b][t] for b in range(n) for t in range(6)))
    check([[g[t][0] for t in range(6)] for g in got] == exp and diff > 100, f'LFO 2 -> vitesse de LFO 1 : k1 = borne(SPD + q2) à chaque bloc, LFO 1 tourne avec ({diff} sorties de LFO 1 différentes de LFO 1 seul)')
    l2 = [lfo(spd=24576, mult=5, wave=1, dest=0, dep=32512) for _ in range(6)]
    l3 = [lfo(spd=24576, mult=5, wave=1, dest=12 if t == 4 else 0, dep=32512) for t in range(6)]
    P.reset_lfo(syms)
    run(P, tracks(l1, l2, base), sched, [12], 1, syms, table34(l3, none))
    s2, s4, s3 = (P.rd(ST[2], 192), P.rd(ST[4], 192), P.rd(ST[3], 192))
    run(P, tracks(l1, l2, base), sched, [12], 50, syms, table34(l3, none))
    check(P.rd(ST[2], 192) == s2 and P.rd(ST[4], 192) == s4 and (P.rd(ST[3], 192) != s3), 'LFO 2 et LFO 4 sans destination : leurs états ne bougent pas ; LFO 3 (une piste) tourne')
    P.reset_lfo(syms)
    S.reset_lfo()
    P.uc.mem_write(syms['lfo34'], table34(none, none))
    l2 = [lfo(spd=24576, mult=5, wave=1, dest=11, dep=32512) for _ in range(6)]
    tg = tracks(l1, l2, base)
    obj = bytearray(tg)
    for t in range(6):
        struct.pack_into('>H', obj, 14 + 66 * t + 62, 2688)
    out = {S: set(), P: set()}
    moved = 0
    for blk in range(20):
        for r in (S, P):
            r.uc.mem_write(OBJ, bytes(obj))
            r.uc.mem_write(TGT, tg)
            r.w32(ARG, TGT)
            r.w32(ARG + 4, 0)
            r.uc.reg_write(A[2], OBJ)
            r.uc.reg_write(A[3], ARG)
            r.uc.reg_write(A[7], STACK - 64)
            r.uc.emu_start(SITE, SITE_END, count=1000000)
            out[r] |= {(r.r16(OBJ + 14 + 66 * t + 62), r.r16(OBJ + 14 + 66 * t + 20)) for t in range(6)}
        moved += sum((P.r16(OBJ + 14 + 66 * t + 22) != 16384 for t in range(6)))
    check(out[S] == {(2688, 16384)} and out[P] == {(2816, 16384)} and (moved > 0), f"k = 31 (destination de LFO 2) recopié brut des cibles comme k = 4 : 0x0a80 en cours de lissage -> 0x0b00, LFO 2 module k = 11 et jamais k = 10 ({moved} mots modulés) ; l'origine n'y touche pas")
    check(not (S.bad or P.bad or S.asserts or P.asserts), "aucun accès hors mémoire, aucune assertion de l'OS")

def ui(base_img, img, rt, syms):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    bound = img[1074111721 - BASE]
    page = syms['page']
    ok = {0: True, 1: True, 2: True, 3: True}
    for pg in range(4):
        P.w8(page, pg)
        for i in range(bound + 8):
            ks, kp = (s32(S.call(ID2K, i)), s32(P.call(ID2K, i, check='id -> k')))
            exp = ks if pg == 0 or i not in OWN else 28 + OWN[i] if pg == 1 else -1
            ok[pg] &= kp == exp
    P.w8(page, 0)
    check(ok[0], f"page LFO 1 : id -> k = l'origine pour les {bound + 8} identifiants (borne {bound})")
    check(ok[1], "page LFO 2 : SPD, MULT, WAVE, DEST, DEP -> k = 28, 29, 30, 31, 32 ; tout le reste = l'origine")
    check(ok[2] and ok[3], "pages LFO 3/4 : ces 5 identifiants -> -1 (aucun mot du son) ; tout le reste = l'origine")
    ks = {s32(S.call(ID2K, i)) for i in range(bound + 1)}
    k2i = {S.call(K2ID, k, m) for k in range(28, 33) for m in range(24)}
    check(not ks & set(range(28, 33)) and k2i == {0}, f'aucun descripteur ne vise k = 28..32 ({bound + 1} identifiants ; k -> identifiant = 0 pour 24 machines)')
    view = VIEWOBJ + 56
    P.w32(syms['view'], view)
    P.stub(ORIG_KEY, P.logged('orig', 119))
    P.stub(NEEDS_REDRAW, P.logged('redraw'))
    seq = [(8, 0, 119, 0, 0, True, False), (8, 1, 1, 1, 1, False, True), (8, 9, 119, 1, 1, True, False), (8, 0, 1, 1, 0, False, False), (8, 3, 119, 1, 0, True, False), (9, 1, 119, 1, 0, True, False), (8, 1, 1, 2, 1, False, True), (8, 0, 1, 2, 0, False, False), (8, 1, 1, 3, 1, False, True), (8, 0, 1, 3, 0, False, False), (8, 1, 119, 3, 0, True, False), (8, 0, 119, 3, 0, True, False)]
    good = True
    for code, flags, ret, pg, eat, orig, redraw in seq:
        P.uc.mem_write(EVT, struct.pack('>5I', 0, 0, 0, code, flags))
        P.log.clear()
        r = P.call(P.r32(P_KEY), view, EVT, check='touche')
        names = [x[0] for x in P.log]
        good &= r == ret and P.r8(page) == pg and (P.r8(syms['eat']) == eat) and (('orig' in names) == orig) and ((('redraw', view) in [x[:2] for x in P.log]) == redraw)
    check(good, "touche [LFO] : appui -> LFO 2, 3, 4 (redessin), relâchement avalé, répétition / FUNC / autre touche / appui sur LFO 4 -> l'original (il ferme la page au relâchement)")
    P.stub(VIEW_CTOR, P.logged('ctor', 85))
    P.w8(page, 2)
    P.w8(syms['eat'], 1)
    P.log.clear()
    r = P.call(syms['lfo_ctor'], VIEWOBJ, check='création')
    check(r == 85 and P.log == [('ctor', VIEWOBJ, 0, 0, 0, 0, 0)] and (P.r32(syms['view']) == view) and (P.r8(page) == 0) and (P.r8(syms['eat']) == 0), "création : constructeur d'origine avec le même argument, vue = objet + 56, page LFO 1")
    P.call(syms['lfo_ctor'], 0)
    check(P.r32(syms['view']) == 0, 'création sur une allocation ratée (0) : pas de vue')
    P.stub(VIEW_CTOR, None)
    for other, cleared in ((VIEWOBJ + 1024, False), (VIEWOBJ, True)):
        P.w32(syms['view'], view)
        P.w8(page, 3)
        sp = STACK - 64
        P.uc.mem_write(sp, struct.pack('>3I', 168430090, 185273099, other))
        P.uc.reg_write(A[7], sp)
        P.uc.reg_write(A[2], other)
        P.uc.emu_start(1074632696, 1074632702, count=1000)
        st = (P.r32(syms['view']), P.r8(page))
        check(st == ((0, 0) if cleared else (view, 3)) and P.uc.reg_read(A[2]) == 168430090, f"destruction {('de la vue LFO : page LFO 1, plus de vue' if cleared else 'd un autre objet : rien')}")
    P.w32(syms['view'], view)
    for addr in (CUR_PROJ, PROJ_SEQ, SEL_TRACK):
        P.stub(addr, P.logged(hex(addr)))
    P.log.clear()
    for pg in (2, 3):
        P.w8(page, pg)
        P.call(1073896976, THIS, 33, 768, check='rappel')
    check(P.log == [], 'pages LFO 3/4 : 0x40025e10 (rappels WAVE, MULT, DEST, DEP de la vue) rend la main sans rien faire')
    sel = [0]
    P.stub(CUR_PROJ, lambda a: PROJ)
    P.stub(PROJ_SEQ, lambda a: SEQ)
    P.stub(SEL_TRACK, lambda a: sel[0])
    P.stub(ORIG_GET, P.logged('get', 4660))
    P.stub(ORIG_SET, P.logged('set', 0))
    good = True
    rnd = random.Random(5)
    for pg in (2, 3):
        P.w8(page, pg)
        for t in range(7):
            sel[0] = t
            for i in range(27, 39):
                P.log.clear()
                v = rnd.randrange(32513)
                P.call(P.r32(P_SET), THIS, i, v, 0, 0, check='set')
                g = s32(P.call(P.r32(P_GET), THIS, i, check='get'))
                mine = t < 6 and i in OWN
                at = syms['lfo34'] + 60 * (pg - 2) + 10 * t + 2 * OWN.get(i, 0)
                if mine:
                    good &= P.r16(at) == v and g == v and ([x[0] for x in P.log] == ['redraw']) and (P.log[0][1] == view)
                else:
                    good &= [x[:3] for x in P.log] == [('set', THIS, i), ('get', THIS, i)] and g == 4660
    P.w8(page, 1)
    P.log.clear()
    P.call(P.r32(P_SET), THIS, 29, 5, 0, 0)
    P.call(P.r32(P_GET), THIS, 29)
    good &= [x[0] for x in P.log] == ['set', 'get']
    check(good, "pages LFO 3/4 : SPD, MULT, WAVE, DEST, DEP de la piste sélectionnée dans la table LFO 3 / LFO 4, relus, redessin ; FADE, SPH, MODE, autres réglages, piste FX, page LFO 2 -> l'original")
    for addr in (ORIG_GET, ORIG_SET, CUR_PROJ, PROJ_SEQ, SEL_TRACK):
        P.stub(addr, None)
    for r in (S, P):
        setup_track(r)
    good = True
    for pg in (0, 1):
        P.w8(page, pg)
        for r in (S, P):
            r.uc.mem_write(SOUND + 20, bytes(66))
            r.log.clear()
            for i, v in ((29, 23040), (30, 2816), (31, 12544), (32, 3584), (33, 768), (34, 4608), (35, 512), (36, 9088)):
                r.call(r.r32(P_SET), THIS, i, v, 0, 0, check="set de l'OS")
        sw = [P.r16(SOUND + 20 + 2 * k) for k in range(33)]
        ref = [S.r16(SOUND + 20 + 2 * k) for k in range(33)]
        if pg == 0:
            good &= sw == ref and P.log == S.log
        else:
            exp = list(ref)
            for k, src in zip(range(28, 33), (1, 2, 5, 4, 8)):
                exp[k], exp[src] = (ref[src], 0)
            good &= sw == exp and [x[2] for x in P.log] == [28, 29, 3, 31, 30, 6, 7, 32]
            good &= [s32(P.call(P.r32(P_GET), THIS, i)) for i in (29, 30, 33, 32, 36, 31)] == [23040, 2816, 768, 3584, 9088, 12544]
    P.w8(page, 0)
    check(good, "page LFO 2 : le get/set de l'OS (0x4000ae20, 0x4000ba7a) lit et écrit k = 28..32 du son (SPD, MULT, WAVE, DEST, DEP) et notifie ces k ; FADE, SPH, MODE restent ceux de LFO 1 ; page LFO 1 = l'origine")
    P.stub(ORIG_DRAW, P.logged('draw'))
    P.stub(FILL_RECT, P.logged('fill'))
    P.stub(TEXT, lambda a: P.log.append(('text',) + a[:5] + (P.rd(a[5], 2),)) or 0)
    good = True
    for pg in range(4):
        P.w8(page, pg)
        P.log.clear()
        P.call(P.r32(P_DRAW), view, BMP, check='dessin')
        exp = [('draw', view, BMP)]
        if pg:
            box = ('fill', BMP, 0, 0, 63, 63, M32)
            exp += [box, ('text', BMP, FONT, 32, 34, 2, b'%d\x00' % (pg + 1)), box]
        good &= [e[:3] if e[0] == 'draw' else e for e in P.log] == exp
    P.w8(page, 0)
    for addr in (ORIG_DRAW, FILL_RECT, TEXT, ORIG_KEY, NEEDS_REDRAW):
        P.stub(addr, None)
    check(good, "dessin : l'original, puis sur LFO 2/3/4 le cadre gauche inversé, « 2 »/« 3 »/« 4 » centré avec la police du nom de page en (32, 34), cadre réinversé ; rien sur LFO 1")
    dest_wheel(S, P, syms)
    check(not (S.bad or P.bad or S.asserts or P.asserts), "aucun accès hors mémoire, aucune assertion de l'OS")

def setup_track(r, machine=0):
    r.w32(THIS, ACC_VT)
    r.w32(THIS + 4, TRACKOBJ)
    r.w32(TRACKOBJ, FAKEVT)
    r.w32(FAKEVT + 40, FCODE)
    r.w32(FAKEVT + 16, FCODE + 16)
    r.uc.mem_write(FCODE, b'Nu' * 16)
    r.stub(FCODE, lambda a: SOUND)
    r.stub(FCODE + 16, lambda a: r.log.append(('notify', a[0], r.r32(a[1] + 4))) or 0)
    r.uc.mem_write(SOUND, bytes(100))
    r.w8(SOUND + 38, machine)

def dest_wheel(S, P, syms):
    page, view = (syms['page'], VIEWOBJ + 56)
    sel = [0]
    for r in (S, P):
        setup_track(r, machine=0)
        r.stub(CUR_PROJ, lambda a: PROJ)
        r.stub(PROJ_SEQ, lambda a: SEQ)
        r.stub(SEL_TRACK, lambda a: sel[0])

    def step(r, v, d):
        return s32(r.call(r.r32(P_DELTA), THIS, 32, v, d << 8, check='pas de DEST'))

    def chain(r, start=0):
        seen, v = ([start], start)
        for _ in range(80):
            n = step(r, v, 1)
            if n == v:
                break
            seen.append(n)
            v = n
        return seen
    ref = chain(S)
    ks = [v >> 8 for v in ref]
    good = len(ref) > 5 and all((v & 255 == 0 for v in ref))
    P.w32(syms['view'], 0)
    good &= chain(P) == ref
    P.w32(syms['view'], view)
    for pg in range(4):
        P.w8(page, pg)
        good &= chain(P) == ref and P.r8(page) == pg
    check(good, f"liste des destinations (machine 0) : k = {ks} ; modifié, page fermée ou ouverte sur LFO 1..4 sans destination prise : la même, page rendue (la liste de l'OS ne propose aucun réglage de LFO)")
    good = True
    tests = 0
    t = 3
    sel[0] = t
    for pg in range(4):
        P.w8(page, pg)
        for start in range(len(ref) - 1):
            for taken_at in ((1, 2), (1, 2, 3), (2,), (1, 3)):
                for d in (1, -1):
                    idx = [start + d * j for j in taken_at]
                    if min(idx) < 1 or max(idx) >= len(ref):
                        continue
                    tk = [ks[j] for j in idx]
                    others = [x for x in range(4) if x != pg]
                    dests = {x: 0 for x in range(4)}
                    for x, k in zip(others, tk):
                        dests[x] = k
                    P.w8(SOUND + 28, dests[0])
                    P.w8(SOUND + 82, dests[1])
                    P.w8(syms['lfo34'] + 10 * t + 6, dests[2])
                    P.w8(syms['lfo34'] + 60 + 10 * t + 6, dests[3])
                    taken = {dests[x] for x in others} - {0}
                    v, exp = (ref[start], ref[start])
                    for _ in range(5):
                        n = step(S, v, d)
                        if n == v:
                            exp = ref[start]
                            break
                        v = n
                        if n >> 8 not in taken:
                            exp = n
                            break
                    else:
                        exp = ref[start]
                    good &= step(P, ref[start], d) == exp and P.r8(page) == pg
                    tests += 1
    for x in (SOUND + 28, SOUND + 82, syms['lfo34'] + 10 * t + 6, syms['lfo34'] + 60 + 10 * t + 6):
        P.w8(x, 0)
    P.w8(page, 0)
    check(good and tests > 100, f'DEST saute les destinations prises par les 3 autres LFO de la piste (LFO 1 = son + 28, LFO 2 = son + 82, LFO 3/4 = table), dans les deux sens, {tests} cas ; None toujours permise ; bout de la liste : inchangée')

def sound_bytes(rnd, lfo2):
    b = bytearray(100)
    b[0:4] = b'\x124Vx'
    b[4:20] = bytes((rnd.randrange(65, 91) for _ in range(16)))
    for k in range(33):
        struct.pack_into('>H', b, 20 + 2 * k, rnd.randrange(32513) & ~255 if k in (2, 4, 5, 7, 9) else rnd.randrange(32513))
    struct.pack_into('>H', b, 38, rnd.randrange(6) << 8)
    struct.pack_into('>H', b, 28, rnd.randrange(33) << 8)
    struct.pack_into('>5H', b, 76, *lfo2)
    struct.pack_into('>IHBBI', b, 88, rnd.randrange(23), 16384, rnd.randrange(24), rnd.randrange(128), 127)
    return bytes(b)

def packed(w):
    return (w[0] >> 7 & 255) << 22 | 2 << 30 | (w[1] >> 8 & 31) << 17 | (w[2] >> 8 & 7) << 14 | (w[3] >> 8 & 63) << 8 | w[4] >> 7 & 255

def unpacked(p):
    return [(p >> 22 & 255) << 7, (p >> 17 & 31) << 8, (p >> 14 & 7) << 8, (p >> 8 & 63) << 8, (p & 255) << 7]

def sound(base_img, img, rt, syms, david=None):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    rnd = random.Random(9)
    cases = [[28672, 1024, 0, 0, 16384], [23168, 2816, 768, 3584, 9088], [23295, 2943, 1023, 3839, 9215], [32512, 5888, 1536, 8192, 32512], [0, 0, 0, 0, 0]]
    cases += [[rnd.randrange(32513), rnd.randrange(24) << 8, rnd.randrange(7) << 8, rnd.randrange(33) << 8, rnd.randrange(32513)] for _ in range(20)]
    save_ok = load_ok = old_ok = back_ok = True
    for c in cases:
        snd = sound_bytes(rnd, c)
        for fn in (SND_SAVE2, SND_SAVE1):
            recs = []
            for r in (S, P):
                r.uc.mem_write(SOUND, snd)
                r.uc.mem_write(REC, b'\xa5' * 100)
                ok = r.call(fn, REC, SOUND, check='sauvegarde du son') & 255
                recs.append(r.rd(REC, 100))
            rs, rp = recs
            save_ok &= ok == 1 and rs[:88] == rp[:88] and (rs[92:] == rp[92:]) and (rs[88:92] == bytes(4)) and (int.from_bytes(rp[88:92], 'big') == packed(c))
            if fn == SND_SAVE1:
                continue
            outs = []
            for r, rec in ((S, rs), (P, rp), (S, rp), (P, rs)):
                r.uc.mem_write(REC, rec)
                r.uc.mem_write(SOUND2, b'U' * 100)
                r.call(SND_LOAD, SOUND2, REC, check='chargement du son')
                outs.append(r.rd(SOUND2, 100))
            ls, lp, ls_new, lp_old = outs
            got = list(struct.unpack('>5H', lp[76:86]))
            load_ok &= ls[:76] == lp[:76] and ls[86:] == lp[86:] and (got == unpacked(packed(c)))
            old_ok &= ls[:76] == lp_old[:76] and ls[86:] == lp_old[86:] and (list(struct.unpack('>5H', lp_old[76:86])) == DEFAULTS)
            back_ok &= ls_new == ls
    check(save_ok, f"sauvegarde (formats 2 et 1), {len(cases)} sons : enregistrement = l'origine sauf +88..+91 = LFO 2 empaqueté (marque 10, SPD>>7, MULT, WAVE, DEST, DEP>>7)")
    check(load_ok, "chargement (0x4005aecc, enregistrements au format 2, le seul qu'il relit) : son = l'origine sauf k = 28..32 = LFO 2 relu (SPD, DEP au multiple de 0x80 près : 0x5aff -> 0x5a80)")
    check(old_ok, "son sauvé sans le mod (+88 = 0) : LFO 2 aux défauts (0x7000, 4, TRI, None, 0), le reste = l'origine")
    check(back_ok, 'OS sans le mod : relit un son sauvé avec le mod comme le sien (+88..+91 ignorés)')
    good = True
    for tag in (0, 1090519039, 3238002687, 1073741823):
        snd = sound_bytes(rnd, cases[1])
        P.uc.mem_write(SOUND, snd)
        P.call(SND_SAVE2, REC, SOUND)
        P.w32(REC + 88, tag)
        P.uc.mem_write(SOUND2, b'U' * 100)
        P.call(SND_LOAD, SOUND2, REC)
        good &= list(struct.unpack('>5H', P.rd(SOUND2 + 76, 10))) == DEFAULTS
    check(good, 'marque autre que 10 en +88 : défauts')
    good = True
    for m in range(6):
        outs = []
        for r in (S, P):
            r.uc.mem_write(SOUND2, b'U' * 100)
            r.call(SND_INIT, SOUND2, M32, m, check='son aux défauts')
            outs.append(r.rd(SOUND2, 100))
        good &= outs[0][:76] == outs[1][:76] and outs[0][86:] == outs[1][86:] and (list(struct.unpack('>5H', outs[1][76:86])) == DEFAULTS) and (outs[0][76:86] == bytes(10))
    check(good, "son neuf (0x40061866, machines 0..5) : = l'origine, sauf LFO 2 aux défauts (l'origine y met 0)")
    if david:
        Dv = Rig(david)
        good = True
        for c in cases[:6]:
            snd = sound_bytes(rnd, c)
            Dv.uc.mem_write(SOUND, snd)
            Dv.uc.mem_write(REC, bytes(100))
            Dv.call(SND_SAVE2, REC, SOUND)
            rec = Dv.rd(REC, 100)
            P.uc.mem_write(REC, rec)
            P.uc.mem_write(SOUND2, b'U' * 100)
            P.call(SND_LOAD, SOUND2, REC)
            good &= list(struct.unpack('>5H', P.rd(SOUND2 + 76, 10))) == unpacked(packed(c)) and int.from_bytes(rec[88:92], 'big') == packed(c)
        check(good, 'son sauvé par le .syx de DavidCaruso : même +88..+91, relu ici avec le même LFO 2')
    check(not (S.bad or P.bad or S.asserts or P.asserts), "aucun accès hors mémoire, aucune assertion de l'OS")

def plocks(base_img, img, rt):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    plk_k = [23, 24, 25, 28, 29, 30, 31, 32]
    good = True
    for t in range(8):
        for i in range(48):
            ks, kp = (s32(S.call(PLK_K, t, i)), s32(P.call(PLK_K, t, i, check='identifiant -> k')))
            good &= kp == (plk_k[i - 24] if t <= 5 and 24 <= i <= 31 else ks)
    check(good, "identifiant de rangée -> k : pistes 0..5, identifiants 24..31 -> k = 23, 24, 25, 28..32 ; tout le reste (piste FX comprise) = l'origine")
    rnd = random.Random(4)
    src = bytearray(6 * 4385)
    for t in range(6):
        for s in range(64):
            for k in range(33):
                struct.pack_into('>H', src, t * 4385 + s * 68 + 2 * k, 65535)
    locked = {}
    for t in (0, 5):
        for k in range(1, 33):
            src[t * 4385 + 4352 + k] = 1
            for s in range(64):
                if rnd.random() < 0.3:
                    v = rnd.randrange(32513)
                    struct.pack_into('>H', src, t * 4385 + s * 68 + 2 * k, v)
                    locked[t, k, s] = v
    res = {}
    for name, r in (('origine', S), ('modifié', P)):
        r.uc.mem_write(PSRC, bytes(src))
        r.uc.mem_write(ROWS, bytes(10400))
        r.uc.mem_write(PDST, bytes(6 * 4385))
        a = r.call(PLK_SAVE, ROWS, PSRC, check='enregistrement des p-locks') & 255
        b = r.call(PLK_LOAD, PDST, ROWS, check='relecture des p-locks') & 255
        dst = r.rd(PDST, 6 * 4385)
        back = {}
        for t in (0, 5):
            for k in range(33):
                for s in range(64):
                    v = struct.unpack_from('>H', dst, t * 4385 + s * 68 + 2 * k)[0]
                    if v != 65535:
                        back[t, k, s] = v
        ids = sorted({r.r8(ROWS + 130 * i) for i in range(64)})
        res[name] = (a, b, back, ids)
    exp = {key: v for key, v in locked.items() if key[1] not in (26, 27)}
    a, b, back, ids = res['modifié']
    check(a == b == 1 and back == exp, f'aller-retour 0x4005b95c -> 0x4005b766, 2 pistes, k = 1..32 ({len(exp)} p-locks) : tous relus au même k et au même pas ; k = 26, 27 (état du Sampler de Model-TG) ignorés ; identifiants {ids}')
    a, b, back, ids = res['origine']
    lost = {k for t, k, s in locked if back.get((t, k, s)) != locked[t, k, s]}
    check(lost == set(range(1, 10)) | set(range(23, 33)), f'origine, pour mémoire : les rangées de k = 23..32 reviennent sur k = 0..9 et les écrasent (k perdus : {sorted(lost)}) ; k = 10..22 relus')
    check(not (S.bad or P.bad), 'aucun accès hors mémoire')

def cost(base_img, img, rt, syms):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    base = {k: 16384 for k in range(9, 23)}
    l1 = [lfo(spd=22528, mult=3 + t, wave=t % 6, dest=14, dep=24576, sph=4096, mode=t % 2) for t in range(6)]
    on = [lfo(spd=25600, mult=5, wave=1, dest=11, dep=28672) for _ in range(6)]
    one = [lfo(spd=25600, mult=5, wave=1, dest=11 if t == 0 else 0, dep=28672) for t in range(6)]
    off = [lfo() for _ in range(6)]
    sched = masks_schedule(3, 100)
    out = {}
    for name, r, l2, l34 in (('origine', S, None, None), ('modifié, sans LFO de plus', P, off, table34(off, off)), ('modifié, LFO 2 (une piste)', P, one, table34(off, off)), ('modifié, LFO 2 (6 pistes)', P, on, table34(off, off)), ('modifié, LFO 2 + 3 + 4', P, on, table34(on, on))):
        r.reset_lfo(syms if r is P else None)
        if l34:
            r.uc.mem_write(syms['lfo34'], l34)
        tg = tracks(l1, l2, base)
        n = [r.counted(lambda: r.block(tg, 14400, sched[b], smooth=False))[1] - 3 for b in range(100)]
        out[name] = (sum(n) / len(n), max(n))
    o = out['origine'][0]
    print("     instructions par bloc (appel des LFO, moyenne / max ; en plus de l'origine, et en part d'un bloc de 166 667 cycles à 1,54 cycle par instruction, hors cache) :")
    for name, (avg, mx) in out.items():
        print(f'       {name:28} {avg:7.0f} / {mx:5}   + {avg - o:5.0f}  ({(avg - o) * 1.54 / 1666.67:4.2f} %)')
    z = out['modifié, sans LFO de plus'][0]
    check(z - o < 200, f"sans LFO de plus : + {z - o:.0f} instructions par bloc ({(z - o) * 1.54 / 1666.67:.2f} % d'un bloc)")

def sites(base_img, img, rt, syms):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    rnd = random.Random(8)
    lfo2 = [23168, 2816, 768, 3584, 9088]
    snd = sound_bytes(random.Random(1), lfo2)
    for r in (S, P):
        r.uc.mem_write(SOUND, snd)
    bound = img[1074111721 - BASE]
    PC = mk.UC_M68K_REG_PC

    def one(start, stop, frame=(), regs=None, clobber=(), page=0, view=0, rec=None, differ=(), extra=None):
        init = {k: rnd.getrandbits(32) for k in D + A[:7]}
        init.update(regs or {})
        stack = bytes((rnd.getrandbits(8) for _ in range(128)))
        res = []
        for r in (S, P):
            if r is P:
                P.w8(syms['page'], page)
                P.w32(syms['view'], view)
            r.uc.mem_write(STACK - 128, stack)
            r.uc.mem_write(STACK - 64, b''.join((struct.pack('>I', w & M32) for w in frame)))
            r.uc.mem_write(REC, rec or bytes(range(100)))
            r.uc.mem_write(SOUND2, b'w' * 100)
            r.uc.mem_write(ROWS, b'\xee' * 130)
            for k, v in init.items():
                r.uc.reg_write(k, v)
            r.uc.reg_write(A[7], STACK - 64)
            r.uc.emu_start(start, stop, count=10000)
            res.append(dict(regs={k: r.uc.reg_read(k) for k in D + A}, pc=r.uc.reg_read(PC), stack=r.rd(STACK - 64, 64), REC=r.rd(REC, 100), SOUND2=r.rd(SOUND2, 100), ROWS=r.rd(ROWS, 130)))
        s, p = res
        ok = s['pc'] == p['pc'] == stop and s['stack'] == p['stack']
        ok &= all((s['regs'][k] == p['regs'][k] for k in D + A if k not in clobber))
        ok &= all((s[m] == p[m] for m in ('REC', 'SOUND2', 'ROWS') if m not in differ))
        return ok and (extra is None or extra(s, p))

    def outside(s, p, m, lo, hi):
        return s[m][:lo] + s[m][hi:] == p[m][:lo] + p[m][hi:]
    out = {}
    ids = [24, 25, 26, 255, 255, 27, 28, 29, 30, 31]
    out["0x4005a4ea id -> k jusqu'au retour, page LFO 1 (tous les identifiants), page LFO 2 (hors LFO) (rien)"] = all((one(1074111722, 1074399754, (1074399754, i), {D[1]: bound}, page=pg) for pg in (0, 1) for i in range(bound + 3) if pg == 0 or i not in range(29, 37)))
    out["0x4005aa22 identifiant -> k jusqu'au retour, hors pistes 0..5 x identifiants 24..31 (rien)"] = all((one(1074113058, 1074399754, (218959117, 1074399754, t, i), {D[1]: t, D[2]: 6}) for t, i in ((6, 25), (7, 24), (2, 5), (0, 23), (0, 32), (5, 40), (3, 0), (0, M32), (6, 31), (9, 0), (6, 0), (6, 4), (6, 5))))
    out['0x4005b9c6 rangée de p-locks, k = 0..22 (rien)'] = all((one(1074117062, 1074117070, (), {A[5]: 1074851404, D[4]: 4 * k, D[0]: k, D[2]: t, A[3]: ROWS}) for k in range(23) for t in (0, 5)))
    out['0x4005b9c6 rangée de p-locks, k = 23..32 (rien ; identifiant de plk_id)'] = all((one(1074117062, 1074117070, (), {A[5]: 1074851404, D[4]: 4 * k, D[0]: k, D[2]: t, A[3]: ROWS}, differ=('ROWS',), extra=lambda s, p, k=k, t=t: p['ROWS'][:2] == bytes([ids[k - 23], t]) and s['ROWS'][1:] == p['ROWS'][1:]) for k in range(23, 33) for t in (0, 5)))
    for at in (1074114600, 1074114780):
        out[f'{at:#x} sauvegarde du son (d0 ; +88..+91 = LFO 2 empaqueté)'] = all((one(at, at + 6, (), {A[2]: REC, A[3]: SOUND}, clobber=(D[0],), differ=('REC',), extra=lambda s, p: outside(s, p, 'REC', 88, 92) and int.from_bytes(p['REC'][88:92], 'big') == packed(lfo2) and (p['REC'][92:94] == snd[94:96])) for _ in range(6)))
    recs = [bytes(range(100))] + [bytes(100)] + [bytes((rnd.getrandbits(8) for _ in range(88))) + struct.pack('>I', packed([rnd.randrange(32513), rnd.randrange(24) << 8, rnd.randrange(7) << 8, rnd.randrange(33) << 8, rnd.randrange(32513)])) + bytes(8) for _ in range(6)]
    out['0x4005af1c chargement du son (d0, d1, a1 ; k = 28..32 du son)'] = all((one(1074114332, 1074114338, (), {A[2]: SOUND2, A[3]: REC}, clobber=(D[0], D[1], A[1]), rec=rec, differ=('SOUND2',), extra=lambda s, p, rec=rec: outside(s, p, 'SOUND2', 76, 86) and s['regs'][A[0]] == 1074851496 and (list(struct.unpack('>5H', p['SOUND2'][76:86])) == (unpacked(int.from_bytes(rec[88:92], 'big')) if rec[88] >> 6 == 2 else DEFAULTS))) for rec in recs))
    out['0x400618e2 son aux défauts (d0, d1, a0, a1 ; k = 28..32 du son)'] = all((one(1074141410, 1074141416, (), {A[2]: SOUND2, D[3]: m}, clobber=(D[0], D[1], A[0], A[1]), differ=('SOUND2',), extra=lambda s, p: outside(s, p, 'SOUND2', 76, 86) and list(struct.unpack('>5H', p['SOUND2'][76:86])) == DEFAULTS) for m in range(6)))
    out['0x40025e10 rappels de la vue, pages LFO 1/2 (d0)'] = all((one(1073896976, 1073896982, (1074399754, THIS, 33, 768), clobber=(D[0],), page=pg) for pg in (0, 1) for _ in range(4)))
    out['0x400d97f8 destruction de la vue (a0)'] = all((one(1074632696, 1074632702, (168430090, 1074399754, o), {A[2]: o}, clobber=(A[0],), view=v) for o in (VIEWOBJ, VIEWOBJ + 1024) for v in (0, VIEWOBJ + 56, VIEWOBJ + 1024 + 56)))
    out['0x4000c140 pas de DEST, page fermée (rien)'] = all((one(1073791296, 1073791304, (1074399754, THIS, 768, 256, 1536)) for _ in range(4)))
    out["0x4001c3dc création de la vue, jusqu'à 0x40025798 (d0)"] = all((one(1073857500, 1073895320, (VIEWOBJ, 608), clobber=(D[0],)) for _ in range(4)))
    out["pointeurs get / set / touche, page LFO 1, jusqu'à l'original (d0, d1, a0, a1)"] = all((one_ptr(S, P, syms, rnd, ptr, orig, args) for ptr, orig, args in ((P_GET, ORIG_GET, (THIS, 29)), (P_GET, ORIG_GET, (THIS, 48)), (P_SET, ORIG_SET, (THIS, 29, 4660, 0, 0)), (P_KEY, ORIG_KEY, (VIEWOBJ + 56, EVT)))))
    for name, ok in out.items():
        check(ok, f'{name} : même pile, mêmes registres hors ceux entre parenthèses (que la suite réécrit), même mémoire')
    check(not (S.bad or P.bad), 'aucun accès hors mémoire')

def one_ptr(S, P, syms, rnd, ptr, orig, args):
    P.w8(syms['page'], 0)
    P.uc.mem_write(EVT, struct.pack('>5I', 0, 0, 0, 9, 1))
    for addr in (CUR_PROJ, PROJ_SEQ, SEL_TRACK):
        P.stub(addr, lambda a: 0)
    regs = {k: rnd.getrandbits(32) for k in D + A[:7]}
    sp = STACK - 64
    frame = struct.pack('>I', 1074399754) + b''.join((struct.pack('>I', x) for x in args))
    P.uc.mem_write(sp, frame)
    for k, v in regs.items():
        P.uc.reg_write(k, v)
    P.uc.reg_write(A[7], sp)
    P.uc.emu_start(P.r32(ptr), orig, count=10000)
    ok = P.uc.reg_read(mk.UC_M68K_REG_PC) == orig and P.uc.reg_read(A[7]) == sp and (P.rd(sp, len(frame)) == frame) and all((P.uc.reg_read(k) == v for k, v in regs.items() if k not in (D[0], D[1], A[0], A[1])))
    for addr in (CUR_PROJ, PROJ_SEQ, SEL_TRACK):
        P.stub(addr, None)
    return ok and S.r32(ptr) == orig

def payload_runtimes(tweaks, stock, syntakt_path):
    st_img, out = (None, [])
    for t in sorted((t for t in tweaks if t.get('append')), key=lambda t: t['order']):
        if 'syntakt' in t['append'] and st_img is None:
            import os_dsp
            st_img = os_dsp.dsp_image(syntakt_path)
        out.append((int(t['append']['dest'], 16), build.payload_runtime(t, stock, st_img)))
    return out

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks appliqués avec (ex. model-tg,arp)')
    ap.add_argument('--syntakt', help='Syntakt_OS1.42.syx (ou 1.41), pour les moteurs du Syntakt')
    ap.add_argument('--david', help='le .syx Model-TG-VA-DR-v1 de DavidCaruso : relire ses sons (facultatif)')
    ap.add_argument('--only', default='', help='sections à passer (ex. 0,2,4)')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in TWEAKS.glob('[0-9]*.json')}
    tweak = json.loads(TWEAK.read_text(encoding='utf-8'))
    every = [json.loads(f.read_text(encoding='utf-8')) for i, f in files.items() if i != tweak['id']]
    others = [json.loads(files[i].read_text(encoding='utf-8')) for i in args.others.split(',') if i]
    build.check_conflicts(others + [tweak])
    pl, _ = build.build_payload(others, stock, args.syntakt)
    base = build.apply_writes(stock, sorted(others, key=lambda t: t['order']))[0] + pl
    img = build.apply_writes(stock, sorted(others + [tweak], key=lambda t: t['order']))[0] + pl
    rt = payload_runtimes(others, stock, args.syntakt)
    syms = {k: int(v, 16) for k, v in tweak['symbols'].items()}
    david = T.main_os_from_syx(args.david) if args.david else None
    only = {int(x) for x in args.only.split(',') if x} or set(range(8))
    print(f"firmware : {', '.join((t['id'] for t in sorted(others + [tweak], key=lambda t: t['order'])))}")
    steps = ((0, 'écritures', lambda: writes_ok(stock, img, tweak, every, rt)), (1, "bloc audio sans LFO de plus = l'origine", lambda: audio_identity(base, img, rt, syms)), (2, 'LFO 2, 3, 4', lambda: audio_extra(base, img, rt, syms)), (3, 'interface', lambda: ui(base, img, rt, syms)), (4, 'LFO 2 dans le son', lambda: sound(base, img, rt, syms, david)), (5, 'p-locks dans le pattern', lambda: plocks(base, img, rt)), (6, 'coût', lambda: cost(base, img, rt, syms)), (7, 'accroches au milieu des fonctions', lambda: sites(base, img, rt, syms)))
    for n, name, fn in steps:
        if n in only:
            print(f'{n}. {name}')
            fn()
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
