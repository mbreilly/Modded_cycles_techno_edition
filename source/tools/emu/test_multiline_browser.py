import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import json
import pathlib
import struct
import sys
import zlib
from unicorn import Uc, UC_ARCH_M68K, UC_MODE_BIG_ENDIAN, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
from unicorn import m68k_const as mk
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import sprites
import os_file as T
TWEAK = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13' / '44-multiline-browser.json'
BASE = build.BASE
STOP, STACK = (2415919360, 2415984640)
FAIL = []
DRAW = 1074418588
VTABLE, VT_LEN = (1074889708, 184)
MOVE = 1074210084
ENTER = 1074001350
FONTS_INIT = 1074691276
BITMAP = 1074200946
SCROLL_STUB = 1075085090
SCROLL_HOOK = 1074419105
TICK = 1084722728
LOOP_HEAD = 1074419218
SPRITES = {1090396380: (7, 4, 1075133868, 1075133840), 1090399064: (7, 4, 1075194784, 1075194756), 1090394956: (7, 4, 1075095108, 1075095080), 1090398800: (7, 4, 1075192616, 1075192588), 1090399584: (25, 22, 1075201004, 1075200904), 1090402340: (24, 22, 1075298092, 1075297996)}
NAMES = ['KICKS', 'BD CLASSIC', 'SD CLASSIC BRUSHED LONG NAME', 'HH CLOSED', 'CY RIDE BELL', 'PERC WOODBLOCK', 'TONE SUB BASS', 'CHORD MINOR SEVENTH']
FOLDERS = {0}

def check(ok, msg):
    print(('  ok    ' if ok else '  ECHEC ') + msg, flush=True)
    if not ok:
        FAIL.append(msg)

class Browser:
    THIS, VT, FOLDER, CANVAS, BUF = (2449473536, 2449477632, 2449481728, 2449489920, 2449494016)
    ITEMS, HEAP, FAKE = (2466250752, 2483027968, 2499805184)

    def __init__(self, img, names=NAMES, folders=FOLDERS, special=False, loaded=None, icons=False, drive=False):
        uc = self.uc = Uc(UC_ARCH_M68K, UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(mk.UC_CPU_M68K_ANY)
        uc.mem_map(1073741824, 37748736)
        uc.mem_write(BASE, img)
        uc.mem_map(2415919104, 134217728)
        uc.mem_write(STOP, b'NqNq')
        self.names, self.folders, self.special, self.loaded = (list(names), set(folders), special, loaded)
        self.drive = drive or special
        self.bad, self.trace, self.hooks, self.watch, self.heap = ([], [], {}, {}, self.HEAP)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda u, a, addr, s, v, d: self.bad.append(addr) or False)
        uc.hook_add(UC_HOOK_CODE, self._hook)
        self.call(FONTS_INIT)
        self.call(BITMAP, self.CANVAS, 128, 64, self.BUF, self.BUF + 2048)
        if icons:
            for obj, args in SPRITES.items():
                self.call(BITMAP, obj, *args)
        self._setup()

    def u32(self, a):
        return struct.unpack('>I', self.uc.mem_read(a, 4))[0]

    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack('>I', v & 4294967295))

    def alloc(self, n):
        a, self.heap = (self.heap, self.heap + (n + 15 & ~15))
        return a

    def cow(self, s):
        b = s.encode() + b'\x00'
        rep = self.alloc(12 + len(b))
        self.uc.mem_write(rep, struct.pack('>III', len(s), len(s), 100) + b)
        return rep + 12

    def _hook(self, uc, addr, size, ud):
        if addr in self.watch:
            sp = uc.reg_read(mk.UC_M68K_REG_A7)
            self.trace.append((self.watch[addr], sp, struct.unpack('>6I', uc.mem_read(sp + 4, 24))))
        if addr in self.hooks:
            sp = uc.reg_read(mk.UC_M68K_REG_A7)
            ret = self.hooks[addr](struct.unpack('>6I', uc.mem_read(sp + 4, 24)))
            uc.reg_write(mk.UC_M68K_REG_D0, (ret or 0) & 4294967295)
            uc.reg_write(mk.UC_M68K_REG_PC, self.u32(sp))
            uc.reg_write(mk.UC_M68K_REG_A7, sp + 4)

    def call(self, fn, *args, count=20000000):
        sp = STACK - 1024
        self.uc.mem_write(sp, struct.pack('>I' + 'I' * len(args), STOP, *[a & 4294967295 for a in args]))
        self.uc.reg_write(mk.UC_M68K_REG_A7, sp)
        self.uc.emu_start(fn, STOP, count=count)
        return self.uc.reg_read(mk.UC_M68K_REG_D0)

    def fake(self, k, fn):
        a = self.FAKE + 16 * k
        self.uc.mem_write(a, b'Nu')
        self.hooks[a] = fn
        return a

    def _setup(self):
        uc, t = (self.uc, self.THIS)
        a0 = lambda: uc.reg_read(mk.UC_M68K_REG_A0)
        uc.mem_write(self.VT, bytes(uc.mem_read(VTABLE, VT_LEN)))
        self.w32(self.VT + 12, self.fake(0, lambda a: len(self.names)))

        def entry(a):
            self.w32(a0(), self.ITEMS + a[1])
            self.w32(a0() + 4, 0)
        self.w32(self.VT + 16, self.fake(1, entry))

        def name_of(a):
            self.w32(a0(), self.cow(self.names[a[0] - self.ITEMS]))

        def shown(a):
            self.w32(a0(), self.cow(bytes(uc.mem_read(self.u32(a[1]), 64)).split(b'\x00')[0].decode()))
        self.hooks.update({1074213430: name_of, 1074414174: shown, 1074266848: lambda a: self.alloc(a[0]), 1074266860: lambda a: 0, 1074422700: lambda a: 1})
        fvt = self.FOLDER + 256
        for k in range(32):
            self.w32(fvt + 4 * k, self.fake(16 + k, lambda a: 0))
        self.w32(fvt + 28, self.fake(15, lambda a: 1 if a[1] in self.folders else 0))
        self.w32(self.FOLDER, fvt)
        rows = struct.unpack('>H', bytes(uc.mem_read(1074424244, 2)))[0]
        font = self.u32(1074001746)
        for off, v in ((16, 0), (20, 0), (24, 0), (28, rows), (32, 1), (632, self.FOLDER), (688, self.FOLDER), (640, self.FOLDER if self.drive else self.FOLDER + 64), (648, 1089082572), (652, font), (656, 1), (660, 0), (680, 1)):
            self.w32(t + off, v)
        self.w32(t, self.VT)
        self.w32(t + 584, self.cow('SOUNDS'))
        self.hooks.update({1074253028: lambda a: 1 if self.special else 0, 1074253104: lambda a: 0, 1074592168: lambda a: self.FAKE + 4096, 1074181942: lambda a: 0 if self.loaded is None else 1, 1074183752: lambda a: self.w32(uc.reg_read(mk.UC_M68K_REG_A6) - 20, self.loaded), 1074589764: lambda a: 0, 1074591846: lambda a: 0, 1073802128: lambda a: 0, 1073816594: lambda a: 0, 1074174852: lambda a: 0})
        for a, n in ((1074207132, 'texte'), (1074204526, 'inversé'), (1074208164, 'image'), (SCROLL_STUB, 'défile'), (LOOP_HEAD, 'boucle')):
            self.watch[a] = n

    def select(self, sel, top=0):
        self.w32(self.THIS + 16, sel)
        self.w32(self.THIS + 20, top)

    def move(self, n):
        self.call(MOVE, self.THIS, n)

    def enter(self):
        self.call(ENTER, self.THIS)

    def state(self):
        return tuple((self.u32(self.THIS + k) for k in (16, 20, 24)))

    def draw(self, tick=0):
        self.w32(TICK, tick)
        self.uc.mem_write(self.BUF, bytes(2048))
        self.trace.clear()
        self.bad.clear()
        regs = [mk.UC_M68K_REG_D2 + i for i in range(6)] + [mk.UC_M68K_REG_A2 + i for i in range(5)]
        for i, r in enumerate(regs):
            self.uc.reg_write(r, 1515847680 + i)
        self.call(DRAW, self.THIS, self.CANVAS)
        self.regs_ok = all((self.uc.reg_read(r) == 1515847680 + i for i, r in enumerate(regs))) and self.uc.reg_read(mk.UC_M68K_REG_A7) == STACK - 1024 + 4
        return self

    def texts(self):
        out = []
        for name, _, a in self.trace:
            if name == 'texte' and 10 < a[3] < 51:
                s = bytes(self.uc.mem_read(a[5], 64)).split(b'\x00')[0].decode(errors='replace')
                out.append((a[2], a[3], s[:a[4]] if a[4] < 65536 else s))
        return out

    def pixels(self):
        buf = bytes(self.uc.mem_read(self.BUF, 1024))
        return [[struct.unpack('>I', buf[8 * x + 4 * (y // 32):8 * x + 4 * (y // 32) + 4])[0] >> 31 - y % 32 & 1 for x in range(128)] for y in range(64)]

def png(path, screens, scale=4):
    gap = 8
    w = len(screens) * 128 * scale + (len(screens) - 1) * gap
    h = 64 * scale
    rows = []
    for yy in range(h):
        y = 63 - yy // scale
        line = bytearray()
        for k, px in enumerate(screens):
            if k:
                line += bytes([64]) * gap
            for x in range(128):
                line += bytes([240 if px[y][x] else 16]) * scale
        rows.append(b'\x00' + bytes(line))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 4294967295)
    data = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b''.join(rows), 9)) + chunk(b'IEND', b'')
    pathlib.Path(path).write_bytes(data)

def writes(stock, tweak):
    try:
        build.apply_writes(stock, [tweak])
        check(True, f"{len(tweak['writes'])} écritures : octets d'origine conformes")
    except SystemExit as e:
        check(False, str(e))
    mine = [(w['off'] + BASE, bytes.fromhex(w['new'])) for w in tweak['writes']]
    clash = []
    for f in sorted(TWEAK.parent.glob('*.json')):
        if f.name in ('device.json', TWEAK.name):
            continue
        t = json.loads(f.read_text(encoding='utf-8'))
        for w in t['writes']:
            a, n = (w['off'] + BASE, bytes.fromhex(w['new']))
            for b, m in mine:
                lo, hi = (max(a, b), min(a + len(n), b + len(m)))
                if lo < hi and n[lo - a:hi - a] != m[lo - b:hi - b]:
                    clash.append((t['id'], hex(lo)))
    check(not clash, f'aucun recouvrement avec les autres tweaks {sorted(set(clash))[:4]}')
    check(all((b + len(m) <= SCROLL_HOOK or b >= SCROLL_HOOK + 3 for b, m in mine)), "rien sur l'appel détourné par browser-scroll et Model-TG (0x400a55a1..0x400a55a3)")
    va, size = sprites.zone(1075381428)
    code = [(b, m) for b, m in mine if len(m) > 64]
    refs = [i for i in range(0, len(stock) - 3, 2) if va <= struct.unpack('>I', stock[i:i + 4])[0] < va + size]
    same = stock[va - BASE:va - BASE + size] == stock[sprites.SHARED_47 - BASE:sprites.SHARED_47 - BASE + size]
    img = build.apply_writes(stock, [tweak])[0]
    moved = img[1074448260 - BASE:1074448260 - BASE + 4] == sprites.SHARED_47.to_bytes(4, 'big')
    check(len(code) == 1 and code[0][0] == va and (len(code[0][1]) <= size) and (refs == [1074448260 - BASE]) and same and moved, f'code ({len(code[0][1])} o) dans le masque libéré {va:#x} ({size} o), que seul son constructeur désigne et qui pointe maintenant sur un masque identique ({sprites.SHARED_47:#x})')

def screen(base, img):
    a = Browser(base).draw()
    b = Browser(img).draw()
    ta, tb = (a.texts(), b.texts())
    print(f'        origine : {ta}')
    print(f'        modifié : {tb}')
    rows = [s for x, y, s in tb if x >= 9]
    ys = [y for x, y, s in tb if x >= 9]
    check(not a.bad and (not b.bad) and a.regs_ok and b.regs_ok, 'dessin exécuté sans accès hors mémoire ; pile et registres d0-d7/a2-a6 rendus intacts')
    check(len(ta) == 1 and ta[0][2] == NAMES[0][:len(ta[0][2])], 'origine : un seul nom')
    check(rows[:3] == ['KICKS', 'BD CLASSIC', 'SD CLASSIC BRUSHED'[:len(rows[2])]] and ys == sorted(ys, reverse=True) and (len(set(ys)) == 3), f"modifié : 3 noms dans l'ordre, du haut vers le bas (y {ys})")
    check([s for x, y, s in tb if x == 2] == ['>'] and [y for x, y, s in tb if x == 2] == ys[:1], '« > » sur la ligne du curseur (la 1re)')
    pa, pb = (a.pixels(), b.pixels())
    check(pa[51:] == pb[51:] and pa[:11] == pb[:11], "titre, compteur et « Fn=Menu » identiques à l'origine")
    check(not any((pb[y][x] for y in range(11, 51) for x in range(121, 128))), 'rien au-delà de x = 120 entre le titre et le compteur (place des flèches)')
    loops = [sp for n, sp, _ in b.trace if n == 'boucle']
    check(len(loops) == 4 and len(set(loops)) == 1, f'pile identique à chaque tour de la boucle des lignes ({len(loops)})')

def moves(base, img):
    a, b = (Browser(base), Browser(img))
    n = len(NAMES)
    seen, ok = ([], True)
    for step in [1] * n + [-1] * n:
        a.move(step)
        b.move(step)
        sa, sb = (a.draw().texts(), b.draw().texts())
        sel, top = (b.u32(b.THIS + 16), b.u32(b.THIS + 20))
        cur = [y for x, y, s in sb if x == 2]
        names = {y: s for x, y, s in sb if x >= 9}
        under = names.get(cur[0]) if cur else None
        ok &= a.u32(a.THIS + 16) == sel and under is not None and sa[0][2].startswith(under[:8]) and (0 <= sel - top < 3) and ([s[:5] for s in names.values()] == [x[:5] for x in NAMES[top:top + 3]])
        seen.append((sel, top))
    print(f'        (sélection, 1re ligne) : {seen}')
    check(ok and max((s for s, t in seen)) == n - 1 and (seen[-1] == (0, 0)) and (max((t for s, t in seen)) == n - 3) and (len(seen) == 2 * n), "jusqu'au bout et retour : le nom sous « > » est celui de l'origine, la liste défile d'une ligne à la fois")

def small(base, img):
    names = ['KICKS', 'BD CLASSIC', 'SD CLASSIC']
    seen, ok = ([], True)
    for root, n in ((False, 2), (False, 3), (True, 1), (True, 2), (True, 3)):
        a, b = (Browser(base, names=names[:n], special=root), Browser(img, names=names[:n], special=root))
        start = 0 if root else 1
        a.select(start, start)
        b.select(start, start)
        for step in (0, -1, 1, 1, 1, -1, -1, -1):
            if step:
                a.move(step)
                b.move(step)
            sa, sb = (a.draw().texts(), b.draw().texts())
            sel, top = (b.u32(b.THIS + 16), b.u32(b.THIS + 20))
            rows = [s for x, y, s in sb if x >= 9]
            cur = [y for x, y, s in sb if x == 2]
            under = {y: s for x, y, s in sb if x >= 9}.get(cur[0]) if len(cur) == 1 else None
            ok &= a.u32(a.THIS + 16) == sel and (not b.bad) and b.regs_ok and (rows == names[top:n]) and (under is not None) and sa and sa[0][2].startswith(under[:7])
            seen.append((root, n, sel, top, len(rows)))
    check(ok, "petits dossiers (1 à 3 entrées, à la racine et ailleurs) : toutes leurs entrées à l'écran, « > » sur celle de l'origine, dans les deux sens")

def subfolder(base, img):
    names = ['..', 'KICKS', 'BD CLASSIC', 'SD CLASSIC', 'HH CLOSED', 'CY RIDE']
    ok, tops, nodraw = (True, [], True)
    for n in (2, 3, 4, 6):
        a = Browser(base, names=names[:n], folders={0}, drive=True)
        b = Browser(img, names=names[:n], folders={0}, drive=True)
        a.enter()
        b.enter()
        ok &= b.state() == (1, 1, 0)
        sels = []
        for step in [0, -1] + [1] * n + [-1] * n:
            if step:
                a.move(step)
                b.move(step)
            sa, sb = (a.draw().texts(), b.draw().texts())
            sel, top, _ = b.state()
            rows = [s for x, y, s in sb if x >= 9]
            cur = [y for x, y, s in sb if x == 2]
            under = {y: s for x, y, s in sb if x >= 9}.get(cur[0]) if len(cur) == 1 else None
            ok &= a.state()[0] == sel and top >= 1 and (0 <= sel - top < 3) and (rows == names[top:min(n, top + 3)]) and (under is not None) and sa and sa[0][2].startswith(under[:7]) and (not b.bad) and b.regs_ok
            sels.append(sel)
            if n == 6:
                tops.append(top)
        c = Browser(img, names=names[:n], folders={0}, drive=True)
        c.enter()
        for step, want in zip([1] * n + [-1] * n, sels[2:]):
            c.move(step)
            nodraw &= c.state()[0] == want and 0 <= c.state()[2] == c.state()[0] - c.state()[1] < 3
    print(f'        1re ligne, 6 entrées : {tops}')
    check(ok and tops == [1, 1, 1, 1, 2, 3, 3, 3, 3, 3, 2, 1, 1, 1], "sous-dossier de +Drive : sélections de l'origine, « > » qui suit le curseur, la liste défile aux bords, l'entrée 0 (dossier parent) jamais à l'écran")
    check(nodraw, 'sous-dossier, sans dessin entre deux déplacements : la même suite, la fenêtre reste cohérente')

def marks(img):
    b = Browser(img, loaded=4)
    b.select(4, 2)
    b.draw()
    inv = [a for n, _, a in b.trace if n == 'inversé']
    tb = b.texts()
    y4 = [y for x, y, s in tb if s.startswith('CY RIDE')]
    check(len(inv) == 1 and y4 and (inv[0][2] == y4[0] - 2) and (inv[0][1] == 7), f"son chargé (entrée 4, à l'écran) : son nom inversé sur sa ligne {inv[:1]}")
    b.select(0, 0)
    b.draw()
    check(not [a for n, _, a in b.trace if n == 'inversé'], "son chargé hors de l'écran : rien d'inversé")
    px = b.pixels()
    y0 = [y for x, y, s in b.texts() if s == 'KICKS'][0]
    folder = [[px[y0 + dy][9 + dx] for dx in range(7)] for dy in range(8, -1, -1)]
    want = [[0] * 7, [0] * 7, [1, 1, 1, 0, 0, 0, 0]] + [[1] * 7] * 5 + [[0] * 7]
    check(folder == want and [s for x, y, s in b.texts() if s == 'KICKS'] and ([x for x, y, s in b.texts() if s == 'KICKS'] == [18]), 'dossier : repère de 7 px en x 9, nom en x 18')
    c = Browser(img, names=NAMES[:4] + ['LAST'], special=True)
    c.select(2, 2)
    c.draw()
    px, tc = (c.pixels(), c.texts())
    yl = [y for x, y, s in tc if s == 'LAST']
    ring = [[px[yl[0] + dy][9 + dx] for dx in range(7)] for dy in range(7, 0, -1)] if yl else []
    want = [[1] * 7] + [[1, 0, 0, 0, 0, 0, 1]] * 5 + [[1] * 7]
    check(ring == want and [x for x, y, s in tc if s == 'LAST'] == [18], 'entrée spéciale (fin de liste, à la racine) : carré creux de 7 px, nom en x 18')

def empty(img):
    b = Browser(img, names=['X']).draw()
    t = [(x, y, s) for x, y, s in b.texts()]
    check(t == [(9, 40, '<EMPTY>')] and (not b.bad), f'dossier vide : « <EMPTY> » sur la 1re ligne {t}')

def scroll(img, has_scroll):
    b = Browser(img)
    b.select(2, 1)
    shots = []
    for k in range(40):
        b.draw(tick=k * 1024)
        stubs = [a for n, _, a in b.trace if n == 'défile']
        shots.append((stubs, b.texts()))
    stubs = [s for s, _ in shots]
    lines = [{y: s for x, y, s in t if x >= 9} for _, t in shots]
    cur_y = [y for x, y, s in shots[0][1] if x == 2][0]
    others = {y for y in lines[0] if y != cur_y}
    if not has_scroll:
        check(all((not s for s in stubs)) and len({l[cur_y] for l in lines}) == 1, "sans browser-scroll ni Model-TG : aucun défilement, comme à l'origine")
        return
    firsts = sorted({l[cur_y][:3] for l in lines})
    check(all((len(s) == 1 and s[0][3] == cur_y for s in stubs)), f'une seule ligne par dessin passe par le défilement : celle du curseur (y {cur_y})')
    check(len(firsts) > 3 and all((len({l[y] for l in lines}) == 1 for y in others)), f'le nom sous le curseur défile ({len(firsts)} positions), les autres restent en place')

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks appliqués avant (ex. model-tg-st,…)')
    ap.add_argument('--syntakt', help='Syntakt_OS1.42.syx, pour les moteurs du Syntakt')
    ap.add_argument('--png', help="dossier où écrire des images de l'écran (origine | modifié)")
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    by_id = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in TWEAK.parent.glob('*.json') if f.name != 'device.json'}
    tweaks = [json.loads(by_id[i].read_text(encoding='utf-8')) for i in args.others.split(',') if i]
    tweak = json.loads(TWEAK.read_text(encoding='utf-8'))
    pl, _ = build.build_payload(tweaks, stock, args.syntakt)
    base = build.apply_writes(stock, tweaks)[0] + pl
    img = build.apply_writes(stock, sorted(tweaks + [tweak], key=lambda t: t['order']))[0] + pl
    has_scroll = base[SCROLL_HOOK - BASE:SCROLL_HOOK - BASE + 3] != stock[SCROLL_HOOK - BASE:SCROLL_HOOK - BASE + 3]
    print(f"firmware : {', '.join((t['id'] for t in tweaks + [tweak]))}")
    print('écritures')
    writes(stock, tweak)
    print('écran')
    screen(base, img)
    print("déplacement du curseur (vraie liste de l'OS)")
    moves(base, img)
    small(base, img)
    subfolder(base, img)
    print('son chargé, dossiers, entrée spéciale')
    marks(img)
    print('dossier vide')
    empty(img)
    print('noms longs' + (' (défilement de browser-scroll / Model-TG)' if has_scroll else ''))
    scroll(img, has_scroll)
    if args.png:
        out = pathlib.Path(args.png)
        out.mkdir(parents=True, exist_ok=True)
        for name, moves_, loaded in (('navigateur-multiligne.png', 2, 1), ('navigateur-multiligne-dossier.png', 0, None)):
            shots = []
            for im in (base, img):
                b = Browser(im, loaded=loaded, icons=True)
                for _ in range(moves_):
                    b.move(1)
                shots.append(b.draw(tick=6144).pixels())
            png(out / name, shots)
            print(f'  image : {out / name}')
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
