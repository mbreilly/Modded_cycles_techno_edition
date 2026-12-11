from stock import OS
import argparse
import json
import pathlib
import struct
import subprocess
import sys
import tempfile
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import build
import toolchain as gx
import os_file as T
SRC = HERE / 'machines' / 'boot_anim'
BASE = gx.BASE
W, H = (128, 64)
BODY, BODY_END = (1074084460, 1074085492)
TASK_PEA = (1074084398, OS('5362e:4:44df176319cbb6f9'))
NF = 80
TYPE = 40
RELEASE_VERSION = '1.23'
VARIANTS = {'': dict(out='43-boot-anim.json', id='boot-anim', name='Animation de démarrage modded-cycles', side=16, gap=4, ly=5, grow=(2, 6, 10, 14, 18, 18), hole=10, core=6, lines=('modded-cycles',), ty=None, rate=2, hold=10), 'mfc': dict(out='43-boot-anim-mfc.json', id='boot-anim-mfc', name='Animation de démarrage « modded f**king cycles 1.0 » (m_reilly)', side=14, gap=2, ly=2, grow=(2, 6, 10, 14, 16, 16), hole=8, core=4, lines=('modded f**king', 'cycles 1.0'), ty=(32, 48), rate=1, hold=60), 'te': dict(out='43-boot-anim-te.json', id='boot-anim-te', name='Animation de démarrage « modded cycles / techno edition » (version publique)', side=14, gap=2, ly=2, grow=(2, 6, 10, 14, 16, 16), hole=8, core=4, lines=('modded cycles', 'techno edition', 'v' + RELEASE_VERSION), ty=(32, 48, 12), tx=(None, None, 'right'), rate=1, hold=60)}
TWEAK_DIR = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
FONT = {'m': ['', '', '', '#########.', '##########', '##..##..##', '##..##..##', '##..##..##', '##..##..##', '##..##..##', '##..##..##'], 'o': ['', '', '', '.#####.', '#######', '##...##', '##...##', '##...##', '##...##', '#######', '.#####.'], 'd': ['.....##', '.....##', '.....##', '.######', '#######', '##...##', '##...##', '##...##', '##...##', '#######', '.######'], 'e': ['', '', '', '.#####.', '#######', '##...##', '#######', '#######', '##.....', '#######', '.######'], '-': ['', '', '', '', '', '', '#####', '#####'], 'c': ['', '', '', '.#####', '######', '##....', '##....', '##....', '##....', '######', '.#####'], 'y': ['', '', '', '##...##', '##...##', '##...##', '##...##', '##...##', '##...##', '#######', '.######', '.....##', '#######', '######.'], 'l': ['##'] * 11, 's': ['', '', '', '.#####', '######', '##....', '#####.', '.#####', '....##', '######', '#####.'], 'f': ['..###', '.####', '.##..', '#####', '#####', '.##..', '.##..', '.##..', '.##..', '.##..', '.##..'], '*': ['', '', '', '..##..', '#.##.#', '.####.', '.####.', '#.##.#', '..##..'], 'k': ['##.....', '##.....', '##.....', '##...##', '##..##.', '##.##..', '####...', '####...', '##.##..', '##..##.', '##...##'], 't': ['.##..', '.##..', '.##..', '#####', '#####', '.##..', '.##..', '.##..', '.##..', '.####', '..###'], 'h': ['##.....', '##.....', '##.....', '######.', '#######'] + ['##...##'] * 6, 'i': ['##', '##', '', '##', '##', '##', '##', '##', '##', '##', '##'], 'n': ['', '', '', '######.', '#######', '##...##', '##...##', '##...##', '##...##', '##...##', '##...##'], 'g': ['', '', '', '.######', '#######', '##...##', '##...##', '##...##', '##...##', '#######', '.######', '.....##', '#######', '######.'], ' ': ['....'], 'v': ['', '', '', '##...##', '##...##', '##...##', '##...##', '.##.##.', '.##.##.', '..###..', '..###..'], '1': ['..##', '.###', '####'] + ['..##'] * 8, '2': ['.#####.', '#######', '##...##', '.....##', '....###', '..####.', '.###...', '###....', '##.....', '#######', '#######'], '3': ['######.', '#######', '.....##', '.....##', '.#####.', '.######', '.....##', '.....##', '.....##', '#######', '######.'], '4': ['##...##', '##...##', '##...##', '##...##', '#######', '.######', '.....##', '.....##', '.....##', '.....##', '.....##'], '5': ['#######', '#######', '##.....', '##.....', '######.', '#######', '.....##', '.....##', '.....##', '#######', '######.'], '6': ['.#####.', '######.', '##.....', '##.....', '######.', '#######', '##...##', '##...##', '##...##', '#######', '.#####.'], '7': ['#######', '#######', '.....##', '....###', '...###.', '..###..', '..##...', '..##...', '..##...', '..##...', '..##...'], '8': ['.#####.', '#######', '##...##', '##...##', '.#####.', '#######', '##...##', '##...##', '##...##', '#######', '.#####.'], '9': ['.#####.', '#######', '##...##', '##...##', '##...##', '#######', '.######', '.....##', '.....##', '.######', '.#####.'], '.': [''] * 9 + ['##', '##'], '0': ['.#####.', '#######'] + ['##...##'] * 7 + ['#######', '.#####.']}
TROWS = 14
SPACING = 1
BREAK = 65535
GOTO = 32768
MARGIN = 2

def select(variant=''):
    global VARIANT, V, OUT, SIDE, GAP, GROW, HOLE, CORE, RATE, HOLD, LY, CX, CY, SQUARES, ACX, ACY, PUNCH
    global TEXT, COLS, ENDS, TX0, TY0, TX1, TY1, TY_LAST, LINE_Y
    VARIANT, V = (variant, VARIANTS[variant])
    OUT = TWEAK_DIR / V['out']
    SIDE, GAP, GROW, HOLE, CORE, RATE, HOLD, LY = (V[k] for k in ('side', 'gap', 'grow', 'hole', 'core', 'rate', 'hold', 'ly'))
    lx = (W - 2 * SIDE - GAP) // 2
    CX = (lx + SIDE // 2, lx + SIDE + GAP + SIDE // 2)
    CY = (LY + SIDE // 2, LY + SIDE + GAP + SIDE // 2)
    SQUARES = ((CX[0], CY[0], 4), (CX[0], CY[1], 10), (CX[1], CY[1], 16), (CX[1], CY[0], 24))
    ACX, ACY = (CX[1], CY[0])
    PUNCH = 34
    lines = V['lines']
    if len(lines) > 3:
        raise SystemExit('!! trois lignes de texte au plus')
    TEXT = '\n'.join(lines)
    COLS, ENDS, LINE_Y = ([], [], V['ty'] or (LY + 2 * SIDE + GAP + 5,))
    xs, brk = ([], [])
    for i, line in enumerate(lines):
        if i:
            brk.append(len(COLS))
            COLS.append(BREAK)
            ENDS.append(len(COLS))
        start = len(COLS)
        for j, ch in enumerate(line):
            g = FONT[ch]
            for x in range(max((len(r) for r in g))):
                v = 0
                for y, row in enumerate(g):
                    if x < len(row) and row[x] == '#':
                        v |= 1 << TROWS - 1 - y
                COLS.append(v)
            ENDS.append(len(COLS))
            if j < len(line) - 1:
                COLS.extend([0] * SPACING)
        tx = (V.get('tx') or [None] * len(lines))[i]
        xs.append(W - MARGIN - (len(COLS) - start) if tx == 'right' else (W - (len(COLS) - start)) // 2)
    if len(lines) > 2:
        for i, c in enumerate(brk, 1):
            COLS[c] = GOTO | LINE_Y[i] << 7 | xs[i]
    TX0, TY0 = (xs[0], LINE_Y[0])
    TX1, TY1 = (xs[-1], LINE_Y[-1])
    TY_LAST = max(LINE_Y)
    if TY_LAST + TROWS > H or TYPE + (len(ENDS) - 1) * RATE >= NF or min(xs) < 0:
        raise SystemExit('!! le texte ne tient pas (écran ou horaire)')

def text_pixels(n):
    x, y, out = (TX0, TY0, [])
    for c in range(ENDS[n - 1]):
        v = COLS[c]
        if v & GOTO:
            x, y = (v & 127, v >> 7 & 63)
            continue
        out += [(x, y + r) for r in range(TROWS) if v >> TROWS - 1 - r & 1]
        x += 1
    return out
select()

def _square(img, cx, cy, s, on):
    if s <= 0:
        return
    x0, y0 = (cx - s // 2, cy - s // 2)
    for i in range(s):
        e = min(i, s - 1 - i)
        ins = max(0, 2 - e) if s >= 12 else 1 if s >= 5 and e == 0 else 0
        for y in range(y0 + ins, y0 + s - ins):
            img[y][x0 + i] = on

def side(k, f):
    d = f - SQUARES[k][2]
    return 0 if d < 0 else GROW[d] if d < len(GROW) else SIDE

def frame(f):
    img = [[0] * W for _ in range(H)]
    for k, (cx, cy, _) in enumerate(SQUARES):
        _square(img, cx, cy, side(k, f), 1)
    d = f - PUNCH
    if d >= 0:
        _square(img, ACX, ACY, min(2 + 2 * d, HOLE), 0)
        if d >= 4:
            _square(img, ACX, ACY, CORE, 1)
    if f >= TYPE:
        for x, y in text_pixels(min((f - TYPE) // RATE + 1, len(ENDS))):
            img[y][x] = 1
    return img

def frames():
    return [frame(f) for f in range(NF)]

def includes():
    consts = dict(NF=NF, SIDE=SIDE, NGROW=len(GROW), PUNCH=PUNCH, HOLE=HOLE, CORE=CORE, ACX=ACX, ACY=ACY, TYPE=TYPE, NLET=len(ENDS), TX0=TX0, TY0=TY0, TROWS=TROWS, RATE=RATE, NLINES=len(LINE_Y), HOLD=HOLD, TX1=TX1, TY1=TY1)
    inc = '/* Écrit par tools/gen_boot_anim.py */\n' + ''.join((f'\t.equ\t{k}, {v}\n' for k, v in consts.items()))
    data = '/* Écrit par tools/gen_boot_anim.py */\nsq_tab:\t.byte\t' + ', '.join((str(v) for sq in SQUARES for v in sq)) + '\ngrow:\t.byte\t' + ', '.join(map(str, GROW)) + '\ntxt_end:\t.byte\t' + ', '.join(map(str, ENDS)) + '\n\t.balign\t2\ntxt_cols:\n' + ''.join(('\t.word\t' + ', '.join((f'0x{v:04x}' for v in COLS[i:i + 12])) + '\n' for i in range(0, len(COLS), 12)))
    return (inc, data)

def compile_anim():
    inc, data = includes()
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / 'anim.inc').write_text(inc, encoding='utf-8')
        (d / 'anim_data.inc').write_text(data, encoding='utf-8')
        obj, elf, out = (d / 'ba.o', d / 'ba.elf', d / 'anim.bin')
        gx.run([gx.CROSS + 'as', '-mcpu=54418', '-I', str(d), str(SRC / 'boot_anim.S'), '-o', str(obj)])
        gx.run([gx.CROSS + 'ld', '-T', str(SRC / 'boot_anim.ld'), '--no-warn-rwx-segments', '-o', str(elf), str(obj)])
        syms = {}
        for line in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-j', '.anim', str(elf), str(out)])
        addr = int(subprocess.run([gx.CROSS + 'objdump', '-h', str(elf)], capture_output=True, text=True, check=True).stdout.split('.anim')[1].split()[1], 16)
        return (addr, out.read_bytes(), syms)

def build_tweak(stock):
    addr, code, syms = compile_anim()
    if addr != BODY or syms['ba_task'] != BODY or len(code) > BODY_END - BODY:
        raise SystemExit(f'!! {len(code)} o à {addr:#x}, place {BODY_END - BODY} o à {BODY:#x}')
    va, old = TASK_PEA
    if stock[va - BASE:va - BASE + 4] != bytes.fromhex(old) or va + 2 + struct.unpack('>h', bytes.fromhex(old)[2:])[0] != BODY:
        raise SystemExit(f'!! la création de la tâche ({va:#x}) ne pointe plus sur {BODY:#x}')
    if stock[BODY - BASE:BODY - BASE + 4] != bytes.fromhex(OS('1cc:4:866db8ae5d718649')):
        raise SystemExit(f"!! octets d'origine inattendus en {BODY:#x}")
    old = stock[addr - BASE:addr - BASE + len(code)]
    tx = V.get('tx') or [None] * len(V['lines'])
    shown = ' / '.join((l for l, x in zip(V['lines'], tx) if x is None))
    corner = [l for l, x in zip(V['lines'], tx) if x == 'right']
    tweak = {'id': V['id'], 'order': 43, 'name': V['name'], 'description': ["Au démarrage, à la place des carreaux qui clignotent : les quatre carrés arrondis du logo apparaissent un par un, celui d'accent se creuse, puis « " + shown + " » s'écrit dessous" + (f', et « {corner[0]} » en haut à droite, à côté du logo.' if corner else '.'), f"{NF} images de 20 ms et la même fin que l'original (1,8 s en tout) : le démarrage ne dure pas plus longtemps." if HOLD == 10 else f"{NF} images de 20 ms, puis l'image finale tenue {HOLD} images ({(NF + HOLD) * 20 / 1000:.1f} s en tout, {(HOLD - 10) * 20 / 1000:.1f} s de plus que l'original), puis la même fin.", f"Le corps de la tâche d'animation d'origine (0x40053a6c) est réécrit à sa place : {len(code)} o sur {BODY_END - BODY}. Aucune place libre utilisée. Généré par tools/gen_boot_anim.py, notes/39."], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'symbols': {'ba_task': f"{syms['ba_task']:#x}"}, 'writes': [{'off': addr - BASE, 'old': old.hex(), 'new': code.hex()}]}
    if VARIANT:
        others = sorted((v['id'] for k, v in VARIANTS.items() if k != VARIANT))
        tweak = {k: tweak[k] for k in ('id', 'order', 'name', 'description')} | {'conflicts': others} | {k: v for k, v in tweak.items() if k not in ('id', 'order', 'name', 'description')}
    return tweak

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True, help='model-cycles_OS1.13.syx officiel')
    ap.add_argument('--check', action='store_true', help='vérifie que le JSON versionné correspond')
    ap.add_argument('--variant', default='', choices=sorted(VARIANTS), help='variante (vide : celle du flasher)')
    args = ap.parse_args()
    select(args.variant)
    stock = T.main_os_from_syx(args.cycles)
    if build.sha(stock) != json.loads((OUT.parent / 'device.json').read_text(encoding='utf-8'))['section_sha256']:
        raise SystemExit("!! ce n'est pas le MAIN OS 1.13 officiel")
    tweak = build_tweak(stock)
    build.apply_writes(stock, [tweak])
    text = json.dumps(tweak, indent=1, ensure_ascii=False) + '\n'
    print('  ' + tweak['description'][-1])
    if args.check:
        ok = OUT.exists() and OUT.read_text(encoding='utf-8') == text
        print(f"  {OUT.name} {('est à jour' if ok else 'NE CORRESPOND PAS (autre binutils ?)')}")
        raise SystemExit(0 if ok else 1)
    OUT.write_text(text, encoding='utf-8')
    print(f"  écrit : {OUT.relative_to(HERE.parent)} ({len(tweak['writes'])} écriture)")
if __name__ == '__main__':
    main()
