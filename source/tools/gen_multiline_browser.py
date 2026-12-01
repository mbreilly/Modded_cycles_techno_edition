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
import sprites
import os_file as T
SRC = HERE / 'machines' / 'multiline_browser'
OUT = HERE.parent / 'tweaks' / 'model-cycles_OS1.13' / '44-multiline-browser.json'
BASE = gx.BASE
MASK = 1075381428
ROWS = 3
ROW_H = 13
Y0 = 40
X_TEXT = 9
CUR_X = 2
X_MARK = 9
UP_Y, DOWN_Y = (Y0 + 4, Y0 - (ROWS - 1) * ROW_H)
FONT_SMALL = 1089082572
HOOKS = ((1074419080, OS('a5188:6:a710957406ed96ba'), 'ml_row', 20217, '', "chaque ligne : move.l 652(a2),(sp) ; jsr (a5) -> jmp ml_row (sa hauteur ; la ligne du curseur repasse par l'appel d'origine 0x400a559e, que browser-scroll et Model-TG détournent)"), (1074419108, OS('82f7e:6:ecb2bdbe3364d4ea'), 'ml_after', 20217, '', 'après le nom : lea 28(sp),sp ; movea.l -40(fp),a1 -> jmp ml_after (« > », son chargé inversé)'), (1074419218, OS('3711e:8:de96f0f9c514b976'), 'ml_bound', 20153, '600a', "tête de la boucle des lignes : movea.l (a2),a0 ; move.l a2,-(sp) ; movea.l 64(a0),a0 -> jsr ml_bound ; bra.s 0x400a5624 (lignes à dessiner : min(ROWS, nombre d'entrées - 1re ligne), au lieu de min(lignes, d3) ; 0x400a561a..0x400a5623 n'est plus exécuté)"), (1074419566, OS('5f6c:6:71bce7f04f112c25'), 'ml_icon', 20153, '', "icône de dossier ou d'entrée spéciale : jsr 0x40071da4 -> jsr ml_icon (repère de 7 px)"))
PATCHES = ((1074001442, OS('13792:4:334cc791a77e2d00'), OS('7e36:4:da2e468376fd3d59'), 'entrée dans un sous-dossier (0x4003f5c6) : move.l d0,24(a2) -> clr.l 24(a2) (curseur sur la 1re ligne visible : sélection = 1re ligne = a2[680])'), (1074005672, OS('402a8:18:194052055fc2bc14'), '4a826e0a74012542001442aa001825420010', "après chaque déplacement dans un sous-dossier (0x4004067c, appelé par vt[76] 0x400a64be) : l'origine met sélection = 1re ligne = max(sélection, 1), ce qui laisserait le curseur sur la 1re ligne ; désormais tst.l d2 ; bgt.s 1f ; moveq #1,d2 ; move.l d2,20(a2) ; clr.l 24(a2) ; 1: move.l d2,16(a2) : l'entrée 0 (retour au dossier parent) reste interdite, la fenêtre de la liste n'est plus écrasée"), (1074001746, OS('3d1a8:4:4d0ad98cbdc695c2'), f'{FONT_SMALL:08x}', 'police des noms : la grande -> la petite (celle du titre)'), (1074418812, '0026', f'{UP_Y:04x}', 'flèche du haut : y 38 -> en face de la 1re ligne'), (1074418860, '0014', f'{DOWN_Y:04x}', 'flèche du bas : y 20 -> en face de la dernière ligne'), (1074418890, '0002', f'{X_TEXT:04x}', 'x du nom : movea.w #2,a3 -> #X_TEXT'), (1074418984, '0014', f'{Y0:04x}', 'dossier vide : « <EMPTY> » en y 20 -> sur la 1re ligne'), (1074418988, '0002', f'{X_TEXT:04x}', 'dossier vide : « <EMPTY> » en x 2 -> X_TEXT'), (1074419574, '001b', f'{X_MARK:04x}', 'décalage après une icône : lea 27(a3),a3 -> lea X_MARK(a3),a3'), (1074424244, '0001', f'{ROWS:04x}', 'lignes visibles de la liste : pea 1 -> pea ROWS (constructeur 0x400a68fc)'))
SYMBOLS = ('ml_row', 'ml_after', 'ml_icon', 'ml_bound')

def compile_browser():
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        obj, elf, out = (d / 'ml.o', d / 'ml.elf', d / 'cave.bin')
        gx.run([gx.CROSS + 'gcc', '-mcpu=54418', f'-DML_X={X_TEXT}', f'-DML_CUR_X={CUR_X}', f'-DML_Y0={Y0}', f'-DML_ROWH={ROW_H}', f'-DML_ROWS={ROWS}', '-c', str(SRC / 'multiline_browser.S'), '-o', str(obj)])
        gx.run([gx.CROSS + 'ld', '-T', str(SRC / 'multiline_browser.ld'), '--no-warn-rwx-segments', '-o', str(elf), str(obj)])
        syms = {}
        for line in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-j', '.cave', str(elf), str(out)])
        addr = int(subprocess.run([gx.CROSS + 'objdump', '-h', str(elf)], capture_output=True, text=True, check=True).stdout.split('.cave')[1].split()[1], 16)
        return (addr, out.read_bytes(), syms)

def build_tweak(stock):
    addr, code, syms = compile_browser()
    room = sprites.zone(MASK)[1]
    if addr != MASK or len(code) > room:
        raise SystemExit(f'!! {len(code)} o à {addr:#x}, place {room} o à {MASK:#x}')
    old = stock[addr - BASE:addr - BASE + len(code)]
    writes = [{'off': addr - BASE, 'old': old.hex(), 'new': code.hex()}, sprites.redirect_write(MASK)]
    for va, old_hex, sym, op, tail, _ in HOOKS:
        if stock[va - BASE:va - BASE + len(old_hex) // 2] != bytes.fromhex(old_hex):
            raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
        writes.append({'off': va - BASE, 'old': old_hex, 'new': struct.pack('>HI', op, syms[sym]).hex() + tail})
    for va, old_hex, new_hex, _ in PATCHES:
        if stock[va - BASE:va - BASE + len(old_hex) // 2] != bytes.fromhex(old_hex):
            raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
        writes.append({'off': va - BASE, 'old': old_hex, 'new': new_hex})
    writes.sort(key=lambda w: w['off'])
    tweak = {'id': 'multiline-browser', 'order': 44, 'name': 'Navigateur sur plusieurs lignes', 'description': [f"Le navigateur de sons, de dossiers et d'échantillons affiche {ROWS} noms à la fois, en petite police, au lieu d'un seul en gros caractères.", '« > » devant le nom sous le curseur ; le son chargé reste inversé ; un dossier a un petit repère devant son nom. Avec browser-scroll ou Model-TG, seul le nom sous le curseur défile.', "Idée et adresses de départ : un script d'un membre de la communauté (notes/40).", f'Code dans le masque de sprite 47x47 libéré 0x401904b4 (tools/sprites.py) : {len(code)} o. Généré par tools/gen_multiline_browser.py, notes/40.'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
    return tweak

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True, help='model-cycles_OS1.13.syx officiel')
    ap.add_argument('--check', action='store_true', help='vérifie que le JSON versionné correspond')
    args = ap.parse_args()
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
    print(f"  écrit : {OUT.relative_to(HERE.parent)} ({len(tweak['writes'])} écritures, {ROWS} lignes)")
if __name__ == '__main__':
    main()
