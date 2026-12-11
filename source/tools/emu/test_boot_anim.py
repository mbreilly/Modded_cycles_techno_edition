import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import json
import pathlib
import struct
import sys
from unicorn import Uc, UC_ARCH_M68K, UC_MODE_BIG_ENDIAN, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_HOOK_MEM_UNMAPPED
from unicorn import m68k_const as mk
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import gen_boot_anim as G
import os_file as T
TWEAKS = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13'
BASE = build.BASE
FAIL = []
TASK = 1074084460
TIMER_ADD, TIMER_DEL = (1073750340, 1073750528)
SEM_WAIT, SEM_POST1, SEM_TAKE = (1073748682, 1073749120, 1073748798)
TICK_CB, SEM_TICK, SEM_DONE = (1074084280, 1084720664, 1084720672)
BUF_PTRS = 1075090160
SET_PIXEL, FLUSH, BLANK = (1074201016, 1074325026, 1074325178)
BITMAP, DRAW_TEXT = (1074200946, 1074206400)
DIGITS = (1075086680, 1075087600)
SEVEN = ('##########', '##########', '........##', '........##', '......##..', '......##..', '....##....', '....##....', '..##......', '..##......')
PUSHR = 4228104244
TILES = 1090402368
MALLOC = (1074266848, 1074266854)
FREE = 1074266860
LED_LOCK = (1073749188, 1073749494)
STOP = 2667577344
STACK = 2650800128
HEAP, FAKE = (2466250752, 2449473536)

def check(ok, msg):
    print(('  ok    ' if ok else '  ECHEC ') + msg, flush=True)
    if not ok:
        FAIL.append(msg)

class Panel:

    def __init__(self):
        self.ram = [[165 ^ p * 37 + c & 255 for c in range(128)] for p in range(8)]
        self.page = self.col = 0

    def push(self, v):
        b = v & 255
        if v & 256:
            if self.col < 128:
                self.ram[self.page][self.col] = b
            self.col += 1
        elif b & 240 == 176:
            self.page = b & 15
        elif b & 240 == 0:
            self.col = self.col & 240 | b
        elif b & 240 == 16:
            self.col = self.col & 15 | (b & 15) << 4

    def image(self):
        img = [[0] * G.W for _ in range(G.H)]
        for pp in range(8):
            for x in range(128):
                b = self.ram[pp][x]
                for k in range(8):
                    img[pp * 8 + k][x] = b >> k & 1
        return img

class Rig:

    def __init__(self, img, stock_tiles=False):
        uc = self.uc = Uc(UC_ARCH_M68K, UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(mk.UC_CPU_M68K_ANY)
        uc.reg_write(mk.UC_M68K_REG_SR, 9984)
        uc.mem_map(1073741824, 37748736)
        uc.mem_write(BASE, img)
        uc.mem_map(2415919104, 268435456)
        uc.mem_map(4227858432, 1048576)
        uc.mem_write(STOP, b'NqNq')
        self.bad, self.calls, self.frames, self.writes = ([], [], [], set())
        self.panel = Panel()
        self.heap = HEAP
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda u, a, addr, s, v, d: self.bad.append(addr) or False)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._write)
        stubs = {TIMER_ADD: lambda a: self._log('minuteur+', a[0], a[1]), TIMER_DEL: lambda a: self._log('minuteur-', a[0]), SEM_WAIT: self._wait, SEM_POST1: lambda a: self._log('signal', a[0]), SEM_TAKE: self._take, FREE: lambda a: 0}
        for m in MALLOC:
            stubs[m] = self._malloc
        for m in LED_LOCK:
            stubs[m] = lambda a: 0
        for addr, fn in stubs.items():
            uc.hook_add(UC_HOOK_CODE, self._stub(fn), begin=addr, end=addr)
        if stock_tiles:
            pix, mask = (FAKE + 4096, FAKE + 8192)
            uc.mem_write(pix, b'\xff\xff\x00\x00' * 16)
            uc.mem_write(mask, b'\xff\xff\x00\x00' * 16)
            for n in range(10):
                uc.mem_write(FAKE + 28 * n, struct.pack('>IiiiIIB3x', 1074862024, 16, 16, 1, pix, mask, 0))
            self.w32(TILES, FAKE)

    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack('>I', v & 4294967295))

    def r32(self, a):
        return struct.unpack('>I', self.uc.mem_read(a, 4))[0]

    def _stub(self, fn):

        def hook(uc, addr, size, ud):
            sp = uc.reg_read(mk.UC_M68K_REG_A7)
            args = struct.unpack('>4I', uc.mem_read(sp + 4, 16))
            r = fn(args)
            if r is None:
                return
            uc.reg_write(mk.UC_M68K_REG_D0, r & 4294967295)
            uc.reg_write(mk.UC_M68K_REG_PC, struct.unpack('>I', uc.mem_read(sp, 4))[0])
            uc.reg_write(mk.UC_M68K_REG_A7, sp + 4)
        return hook

    def _log(self, *what):
        self.calls.append(what)
        return 0

    def _malloc(self, a):
        p = self.heap
        self.heap += a[0] + 15 & ~15
        return p

    def _wait(self, a):
        self.calls.append(('attente', a[0]))
        if a[0] == SEM_TICK:
            self.frames.append(self.panel.image())
        return 0

    def _take(self, a):
        self.calls.append(('fin', a[0]))
        self.uc.emu_stop()
        return None

    def _write(self, uc, access, addr, size, value, ud):
        if addr == PUSHR:
            self.panel.push(value)
        self.writes.add(addr & ~3)

    def run(self, entry, count=60000000):
        sp = STACK - 256
        self.uc.mem_write(sp, struct.pack('>I', STOP))
        self.uc.reg_write(mk.UC_M68K_REG_A7, sp)
        self.uc.emu_start(entry, STOP, count=count)

    def call(self, fn, *args):
        sp = STACK - 256
        self.uc.mem_write(sp, struct.pack('>I' + 'I' * len(args), STOP, *[x & 4294967295 for x in args]))
        self.uc.reg_write(mk.UC_M68K_REG_A7, sp)
        self.uc.emu_start(fn, STOP, count=2000000)
        return self.uc.reg_read(mk.UC_M68K_REG_D0)

def contract(calls):
    out = []
    for c in calls:
        if out and c == out[-1][0]:
            out[-1] = (c, out[-1][1] + 1)
        else:
            out.append((c, 1))
    return out

def show(img):
    return '\n'.join((''.join(('#' if v else '.' for v in row)) for row in img))

def save(frames, gif, png):
    if not (gif or png):
        return
    from PIL import Image
    on, off, scale = ((31, 36, 87), (178, 182, 226), 4)

    def pic(img):
        im = Image.new('RGB', (G.W, G.H), off)
        im.putdata([on if v else off for row in img for v in row])
        return im.resize((G.W * scale, G.H * scale), Image.NEAREST)
    if gif:
        pics = [pic(f) for f in frames]
        pics[0].save(gif, save_all=True, append_images=pics[1:], duration=[20] * (len(pics) - 1) + [1500], loop=0)
        print(f'  écrit : {gif}')
    if png:
        pic(frames[-1]).save(png)
        print(f'  écrit : {png}')

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--gif', help="écrit l'animation reçue par l'écran (GIF, x4)")
    ap.add_argument('--png', help='écrit sa dernière image (PNG, x4)')
    ap.add_argument('--with', dest='others', default='', help='ids de tweaks appliqués avec (écritures seulement)')
    ap.add_argument('--variant', default='', choices=sorted(G.VARIANTS), help='variante (mfc : celle de m_reilly)')
    args = ap.parse_args()
    G.select(args.variant)
    stock = T.main_os_from_syx(args.cycles)
    tw = json.loads(G.OUT.read_text(encoding='utf-8'))
    patched, _ = build.apply_writes(stock, [tw])
    patched = bytes(patched)
    print('1. écriture')
    w, = tw['writes']
    lo, n = (BASE + w['off'], len(bytes.fromhex(w['new'])))
    check(stock[w['off']:w['off'] + n].hex() == w['old'], "octets d'origine")
    check(lo == G.BODY and lo + n <= G.BODY_END, f'dans le corps de la tâche : {lo:#x}..{lo + n:#x} (fin {G.BODY_END:#x})')
    others = []
    for f in sorted(TWEAKS.glob('*.json')):
        if f.name == 'device.json' or f.name in (v['out'] for v in G.VARIANTS.values()):
            continue
        for ow in json.loads(f.read_text(encoding='utf-8')).get('writes', []):
            a = BASE + ow['off']
            if a < G.BODY_END and a + len(bytes.fromhex(ow['new'])) > G.BODY:
                others.append(f.name)
    check(not others, f"aucun autre tweak n'écrit dans 0x{G.BODY:x}..0x{G.BODY_END:x} {others or ''}")
    va, old = G.TASK_PEA
    check(patched[va - BASE:va - BASE + 4].hex() == old, 'la création de la tâche (0x40053a2e) pointe toujours dessus')
    print("2. repère de l'écran (vrai code de texte de l'OS, vrai Bitmap::setPixel, vrai envoi)")
    r = Rig(patched)
    bmp, txt = (2432696320, 2432700416)
    r.call(BLANK)
    r.call(BITMAP, bmp, 128, 64, r.r32(BUF_PTRS), 0)
    r.uc.mem_write(txt, b'7\x00')
    x0, y0 = (10, 30)
    r.call(DRAW_TEXT, bmp, DIGITS[0], x0, y0, 0, -1, txt)
    r.call(DRAW_TEXT, bmp, DIGITS[1], x0, y0 - 5, 0, -1, txt)
    r.call(FLUSH)
    img = r.panel.image()
    lit = [(x, y) for y in range(G.H) for x in range(G.W) if img[y][x]]
    top = 63 - (y0 + 4)
    seen = [show([row[x0:x0 + 10]]) for row in img[top:top + len(SEVEN)]]
    print('        ' + '\n        '.join(seen))
    check(seen == list(SEVEN) and len(lit) == sum((r.count('#') for r in SEVEN)), f"le « 7 » de l'OS (x = {x0}, y = {y0 - 5}..{y0 + 4}) est à l'endroit : barre en haut, pied en bas à gauche, lignes {top}..{top + len(SEVEN) - 1} de l'écran")
    pts = ((3, 10), (127, 0), (64, 63), (0, 33))
    r.call(BITMAP, bmp, 128, 64, r.r32(BUF_PTRS), 0)
    for x, y in pts:
        r.call(SET_PIXEL, bmp, x, y, 1)
    r.call(FLUSH)
    img = r.panel.image()
    lit = {(x, y) for y in range(G.H) for x in range(G.W) if img[y][x]}
    check(lit == {(x, 63 - y) for x, y in pts}, f"Bitmap::setPixel (x, y) -> (x, 63 - y) à l'écran, pour {pts}")
    check(not r.bad, 'aucun accès hors mémoire')
    print("3. même contrat que l'original")
    rs = Rig(stock, stock_tiles=True)
    rs.run(TASK)
    rp = Rig(patched)
    rp.run(TASK)
    cs, cp = (contract(rs.calls), contract(rp.calls))
    print(f'        origine : {cs}')
    print(f'        modifié : {cp}')
    shape = lambda c: [(k[0], *k[1:]) if k[0] != 'attente' else ('attente',) for k, _ in c]
    check(shape(cs) == shape(cp), 'mêmes appels, dans le même ordre')
    check(cs[0][0] == ('minuteur+', TICK_CB, 2) and cp[0][0] == ('minuteur+', TICK_CB, 2), 'minuteur 0x400539b8 toutes les 2 ticks de 10 ms (20 ms par image)')
    check(cs[1] == (('attente', SEM_TICK), 80 + 10), 'origine : 80 images (carreaux allumés ou éteints) + 10 ticks')
    if G.HOLD == 10:
        check(cp[1] == cs[1], f'modifié : {G.NF} images + 10 ticks, même durée ({(G.NF + 10) * 20} ms)')
    else:
        check(cp[1] == (('attente', SEM_TICK), G.NF + G.HOLD), f"modifié : {G.NF} images + {G.HOLD} ticks ({(G.NF + G.HOLD) * 20} ms, +{(G.HOLD - 10) * 20} ms sur l'original)")
    check(cp[2:] == [(('signal', SEM_DONE), 1), (('minuteur-', TICK_CB), 1), (('fin', SEM_TICK), 1)], 'puis signal 0x40a78620, retrait du minuteur, attente sans fin')
    check(not rs.bad and (not rp.bad), f'aucun accès hors mémoire {[hex(a) for a in (rs.bad + rp.bad)[:4]]}')
    print("4. images envoyées à l'écran")
    sent = rp.frames[1:G.NF + 1]
    want = G.frames()
    bad = [k for k in range(G.NF) if sent[k] != want[k]]
    check(len(sent) == G.NF and (not bad), f'{G.NF} images identiques au modèle, pixel pour pixel' + (f' ; différentes : {bad[:8]}' if bad else ''))
    check(all((f == want[-1] for f in rp.frames[G.NF + 1:])), f'la dernière reste affichée pendant les {G.HOLD} ticks')
    check(rp.frames[0] == [[0] * G.W for _ in range(G.H)], "l'écran est entièrement effacé avant la 1re image")
    lit = sum(map(sum, want[-1]))
    check(lit > 1000, f'dernière image : logo et texte ({lit} pixels allumés)')
    last = rp.frames[G.NF]
    rows = [y for y in range(G.H) if any(last[y])]
    between = range(G.LY + 2 * G.SIDE + G.GAP, G.TY0)
    plain, hollow = ((G.CX[0], G.CY[0]), (G.ACX, G.ACY))
    low = G.TY_LAST + G.TROWS - 1 if any((c in G.TEXT.split('\n')[-1] for c in 'gy')) else G.TY_LAST + 10
    check(rows[0] == G.LY and rows[-1] == low and (not any((any(last[y]) for y in between))) and all((last[y][x] for x, y in (plain, (plain[0] + 4, plain[1]), hollow, (hollow[0] + 6, hollow[1])))) and (not last[hollow[1]][hollow[0] + G.CORE // 2 + 1]), f"dernière image, vue sur l'écran : le logo en haut (ligne {G.LY}), son carré creux en haut à droite, le texte dessous (jusqu'à la ligne {low})")
    if bad:
        print(show(sent[bad[0]]))
        print()
        print(show(want[bad[0]]))
    print('5. écritures')
    bufs = {r.r32(BUF_PTRS), r.r32(BUF_PTRS + 4)}
    ok_ranges = [(b, b + 1024) for b in bufs] + [(BUF_PTRS, BUF_PTRS + 8), (4228104192, 4228104256), (STACK - 65536, STACK)]
    stray = sorted((a for a in rp.writes if not any((lo <= a < hi for lo, hi in ok_ranges))))
    check(not stray, f"seulement les tampons de l'écran, leurs pointeurs, la pile, le DSPI1 {([hex(a) for a in stray[:6]] if stray else '')}")
    if args.others:
        print('6. avec ' + args.others)
        byid = {json.loads(f.read_text(encoding='utf-8'))['id']: json.loads(f.read_text(encoding='utf-8')) for f in TWEAKS.glob('*.json') if f.name != 'device.json'}
        combo, _ = build.apply_writes(stock, sorted([byid[i] for i in args.others.split(',')] + [tw], key=lambda t: t['order']))
        rc = Rig(bytes(combo))
        rc.run(TASK)
        check(contract(rc.calls) == cp, 'mêmes appels')
        check(rc.frames == rp.frames and (not rc.bad), 'mêmes images, aucun accès hors mémoire')
    save(rp.frames[1:G.NF + 1], args.gif, args.png)
    print('RÉSULTAT :', 'ÉCHEC ' + str(len(FAIL)) if FAIL else 'tout est ok')
    sys.exit(1 if FAIL else 0)
if __name__ == '__main__':
    main()
