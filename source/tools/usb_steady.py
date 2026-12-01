from stock import OS
import pathlib
import shutil
import subprocess
import tempfile
import sprites
HERE = pathlib.Path(__file__).resolve().parent
USB6 = HERE / 'machines' / 'usb6'
BASE = 1073742848
CROSS = next((c for c in ('m68k-linux-gnu-', 'm68k-elf-') if shutil.which(c + 'as')), 'm68k-linux-gnu-')
MASK = 1075167300
FEED_AT = 1075167804
HOOKS = ((1074105504, OS('50f82:6:2d5c036095404da5'), 'feed_isr'), (1074107282, OS('58f92:6:a1e225dd424e1770'), 'feed_note'), (1074107342, OS('58f92:6:a1e225dd424e1770'), 'feed_note'))

def assemble(src, at, defsyms=()):
    with tempfile.TemporaryDirectory() as d:
        obj, elf, out = (pathlib.Path(d) / n for n in ('a.o', 'a.elf', 'a.bin'))
        subprocess.run([CROSS + 'as', '-mcpu=54418', *(x for v in defsyms for x in ('--defsym', v)), '-o', str(obj), str(USB6 / src)], check=True)
        subprocess.run([CROSS + 'ld', f'-Ttext={at:#x}', '-e', '0', '-o', str(elf), str(obj)], check=True)
        subprocess.run([CROSS + 'objcopy', '-O', 'binary', '-j', '.text', str(elf), str(out)], check=True)
        syms = {}
        for line in subprocess.run([CROSS + 'nm', str(elf)], capture_output=True, text=True, check=True).stdout.splitlines():
            p_ = line.split()
            if len(p_) == 3:
                syms[p_[2]] = int(p_[0], 16)
        return (out.read_bytes(), syms)

def writes():
    code, syms = assemble('feed.S', FEED_AT)
    lo, n = sprites.zone(MASK)
    if FEED_AT + len(code) > lo + n:
        raise SystemExit(f'!! feed.S : {len(code)} o à 0x{FEED_AT:08x}, au-delà du masque 0x{lo:08x}..0x{lo + n:08x}')
    out = [{'off': FEED_AT - BASE, 'old': 'ff' * len(code), 'new': code.hex()}]
    out += [{'off': va - BASE, 'old': old, 'new': '4eb9' + f'{syms[sym]:08x}'} for va, old, sym in HOOKS]
    out.append(sprites.redirect_write(MASK))
    return sorted(out, key=lambda w: w['off'])
NOTE = "Envoi à l'USB à heure fixe (tools/usb_steady.py, notes/35) : la charge varie avec l'arrêt des voix muettes."

def add_to(tweak):
    steady = writes()
    taken = [(w['off'], w['off'] + len(w['new']) // 2) for w in tweak['writes']]
    for w in steady:
        a, b = (w['off'], w['off'] + len(w['new']) // 2)
        if any((a < y and x < b for x, y in taken)):
            raise SystemExit(f"!! envoi à heure fixe : 0x{a + BASE:08x} déjà écrit par {tweak['id']}")
    tweak['writes'] = sorted(tweak['writes'] + steady, key=lambda w: w['off'])
    tweak['description'] = tweak['description'] + [NOTE]
    return tweak
