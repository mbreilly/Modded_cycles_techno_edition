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
SRC = HERE / 'machines' / 'level_pan'
OUT = HERE.parent / 'tweaks' / 'model-cycles_OS1.13' / '46-level-pan-values.json'
BASE = gx.BASE
CAVES = {'.cave_a': (1075377332, 1075377332, 376), '.cave_b': (1075379316, 1075379316, 376)}
HOOKS = ((1073775090, OS('7df2:6:9655758ad5fef1cf'), 'lp_tick', 20153, "tâche de l'interface, message 5 (minuteur DTIM3, 30 Hz) : jsr 0x40090f48 (service des minuteurs) -> jsr lp_tick"), (1073850958, OS('1a64e:8:14607b32e7a5a2ea'), 'lp_enc', 20217, "début du gestionnaire des encodeurs de l'écran principal (MainScreenView, vtable 0x400ffe20 [17]) : lea -32(sp),sp ; movem.l d2-d7/a2-a3,(sp) -> jmp lp_enc ; nop"), (1073852970, OS('679a:8:be792a6e18460b96'), 'lp_draw', 20217, 'début de MainScreenView::draw (vtable [4]) : link a6,#-64 ; movem.l d2-d7/a2-a5,(sp) -> jmp lp_draw ; nop'))
RAW = ((1073851066, OS('3318:4:a0d3a32cc07dd24b'), OS('f02:4:b89b9000e01202d3'), "LEVEL/DATA sur l'écran principal : pea 2 -> pea 1, 2e argument de 0x4006f73a(événement, 2, 16) (pas par cran ; 16 en mode rapide, inchangé)"),)
SYMBOLS = ('lp_cnt', 'lp_pan', 'lp_lvl')

def compile_lp():
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        obj, elf = (d / 'lp.o', d / 'lp.elf')
        gx.run([gx.CROSS + 'gcc', '-mcpu=54418', '-c', str(SRC / 'level_pan.S'), '-o', str(obj)])
        gx.run([gx.CROSS + 'ld', '-T', str(SRC / 'level_pan.ld'), '--no-warn-rwx-segments', '-o', str(elf), str(obj)])
        syms = {}
        for line in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        heads = subprocess.run([gx.CROSS + 'objdump', '-h', str(elf)], capture_output=True, text=True, check=True).stdout
        secs = {}
        for name in CAVES:
            out = d / (name.strip('.') + '.bin')
            gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-j', name, str(elf), str(out)])
            secs[name] = (int(heads.split(name)[1].split()[1], 16), out.read_bytes())
    return (secs, syms)

def build_tweak(stock):
    secs, syms = compile_lp()
    writes = []
    for name, (mask, lo, room) in CAVES.items():
        addr, code = secs[name]
        if addr != lo or len(code) > room:
            raise SystemExit(f'!! {name} : {len(code)} o à {addr:#x}, place {room} o à {lo:#x}')
        size, shared = (sprites.MASKS[mask][0], sprites.MASKS[mask][3])
        writes.append({'off': addr - BASE, 'old': stock[addr - BASE:addr - BASE + len(code)].hex(), 'new': code.hex()})
        writes.append(sprites.redirect_write(mask))
    for va, old_hex, sym, op, _ in HOOKS:
        old = bytes.fromhex(old_hex)
        if stock[va - BASE:va - BASE + len(old)] != old:
            raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
        new = struct.pack('>HI', op, syms[sym])
        new += b'Nq' * ((len(old) - len(new)) // 2)
        writes.append({'off': va - BASE, 'old': old_hex, 'new': new.hex()})
    for va, old_hex, new_hex, _ in RAW:
        if stock[va - BASE:va - BASE + len(old_hex) // 2].hex() != old_hex:
            raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
        writes.append({'off': va - BASE, 'old': old_hex, 'new': new_hex})
    writes.sort(key=lambda w: w['off'])
    used = {n: len(secs[n][1]) for n in CAVES}
    tweak = {'id': 'level-pan-values', 'order': 46, 'name': "Volume et pan en chiffres sur l'écran principal", 'description': ["Écran principal : en tournant LEVEL/DATA, le volume de la piste sélectionnée (0 à 127) s'affiche en chiffres à la place du haut-parleur de la barre de volume ; avec FUNC tenu, le pan (-64 à 63) à la place du « R » de la barre de pan.", "Le chiffre reste 3 s après le dernier mouvement (90 ticks de l'interface à 30 Hz), puis part au redessin suivant (au plus 1 s après). Pas d'affichage quand la valeur change autrement (MIDI, chargement).", "LEVEL/DATA avance de 1 par cran sur l'écran principal au lieu de 2 (volume et pan, une piste ou TRK pour toutes) ; le mode rapide (x16) ne change pas.", "D'après le mod de djd_oz (envoyé à Maxime le 06/10/2026), réécrit pour s'exécuter en place : même police, mêmes positions.", f"Code et état dans deux masques de sprites 47x47 libérés (tools/sprites.py) : {used['.cave_a']} o en 0x4018f4b4, {used['.cave_b']} o en 0x4018fc74. Généré par tools/gen_level_pan.py, notes/44."], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
    return (tweak, syms)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True, help='model-cycles_OS1.13.syx officiel')
    ap.add_argument('--check', action='store_true', help='vérifie que le JSON versionné correspond')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    if build.sha(stock) != json.loads((OUT.parent / 'device.json').read_text(encoding='utf-8'))['section_sha256']:
        raise SystemExit("!! ce n'est pas le MAIN OS 1.13 officiel")
    tweak, _ = build_tweak(stock)
    build.apply_writes(stock, [tweak])
    text = json.dumps(tweak, indent=1, ensure_ascii=False) + '\n'
    print('  ' + tweak['description'][-1])
    if args.check:
        ok = OUT.exists() and OUT.read_text(encoding='utf-8') == text
        print(f"  {OUT.name} {('est à jour' if ok else 'NE CORRESPOND PAS (autre binutils ?)')}")
        raise SystemExit(0 if ok else 1)
    OUT.write_text(text, encoding='utf-8')
    print(f"  écrit : {OUT.relative_to(HERE.parent)} ({len(tweak['writes'])} écritures)")
if __name__ == '__main__':
    main()
