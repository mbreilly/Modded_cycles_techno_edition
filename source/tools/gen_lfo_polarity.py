from stock import OS
import argparse
import json
import os
import pathlib
import re
import struct
import sys
import tempfile
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import build
import lfo_common as glp
import toolchain as gx
import sprites
import os_file as T
SRC = HERE / 'machines' / 'lfo_polarity'
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
OUT = DEV / '67-lfo-polarity.json'
MS = DEV / '12-mod-settings.json'
SC = DEV / '63-sidechain.json'
BASE = gx.BASE
CROSS = os.environ.get('M68K_ELF_CROSS', 'm68k-elf-')
CANDIDATES = (1075252296, 1075260008, 1075399380, 1075382812, 1075382180, 1075217472, 1075214592, 1075169700, 1075167012)
HOOKS = ((1074339034, OS('918da:6:669e10ad083e7eea'), '4eb9{pol_apply}', 'LFO (0x40091ab2), début de la modulation : mvs.b (a4),d2 ; moveq #32,d5 ; mvs.w d2,d1 -> jsr pol_apply'), (1073901216, OS('26aa0:6:10552f30e94896a1'), '4ef9{pol_setup_tail}', "épilogue du constructeur du menu LFO Setup (0x40026b4c) : movem.l 24(sp),d2-d6/a2-a6 -> jmp pol_setup_tail (la ligne Pol, puis l'épilogue)"), (1073787970, None, '4ef9{pol_nrpn}', 'méthode NRPN du canal FX : jmp sc_nrpn (sidechain) -> jmp pol_nrpn (1:56, puis sc_nrpn)'))
SYMBOLS = ('pol_apply', 'pol_setup_tail', 'pol_nrpn', 'pol_load', 'pol_press', 'pol_draw', 'pol_midi', 'pol_menu_add', 'pol_mask', 'pol_ready')
CFLAGS = [f for f in gx.CFLAGS]

def sidechain():
    sc = json.loads(SC.read_text(encoding='utf-8'))
    return (sc, {k: int(v, 16) for k, v in sc['symbols'].items()})

def pack(sections):
    room = {m: sprites.MASKS[m][0] for m in CANDIDATES}
    used = {m: 0 for m in CANDIDATES}
    out = {}
    for name, size in sorted(sections, key=lambda x: (-x[1], x[0])):
        for m in CANDIDATES:
            at = used[m] + 3 & ~3
            if at + size <= room[m]:
                used[m] = at + size
                out.setdefault(m, []).append(name)
                break
        else:
            raise SystemExit(f'!! pas de masque pour {name} ({size} o)')
    return out

def compile_pol(syms_sc):
    defs = [f"-DSC_NRPN={syms_sc['sc_nrpn']:#x}", f"-DSC_S={syms_sc['S']:#x}"]
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        objs = [d / 'polarity.o', d / 'pol_hooks.o']
        gx.run([CROSS + 'gcc', *CFLAGS, *defs, '-c', str(SRC / 'polarity.c'), '-o', str(objs[0])])
        gx.run([CROSS + 'gcc', '-mcpu=54418', *defs, '-c', str(SRC / 'pol_hooks.S'), '-o', str(objs[1])])
        secs = []
        for o in objs:
            for name, size, _, _ in glp.sections(o):
                if size and name.startswith(('.text.', '.rodata', '.data', '.bss')):
                    secs.append((name, size))
                elif size and name not in ('.comment',) and (not name.startswith('.note')):
                    raise SystemExit(f'!! section inattendue {name} ({size} o)')
        names = [n for n, _ in secs]
        if len(set(names)) != len(names):
            raise SystemExit(f'!! sections en double : {names}')
        placed = pack(secs)
        script = ['SECTIONS {']
        for i, (mask, ns) in enumerate(sorted(placed.items())):
            script.append(f'  .m{i} {mask:#x} : {{ ' + ' '.join((f'. = ALIGN(4); *({n})' for n in ns)) + ' }')
        script += ['  /DISCARD/ : { *(.text) *(.data) *(.bss) *(.comment) *(.note*) }', '}']
        ld, elf = (d / 'pol.ld', d / 'pol.elf')
        ld.write_text('\n'.join(script) + '\n')
        gx.run([CROSS + 'ld', '--no-warn-rwx-segments', '--orphan-handling=error', '-T', str(ld), '-o', str(elf), *map(str, objs)])
        syms = {}
        for line in gx.run([CROSS + 'nm', str(elf)]).splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        out = {}
        for name, size, addr, _ in glp.sections(elf):
            binf = d / (name.strip('.') + '.bin')
            gx.run([CROSS + 'objcopy', '-O', 'binary', '-j', name, str(elf), str(binf)])
            out[addr] = binf.read_bytes().ljust(size, b'\x00')
    return (out, syms)

def build_tweak(stock):
    ms = json.loads(MS.read_text(encoding='utf-8'))
    sc, syms_sc = sidechain()
    with_sc = bytes(build.apply_writes(stock, [ms, sc])[0])
    placed, syms = compile_pol(syms_sc)
    writes = []
    for addr, code in sorted(placed.items()):
        size, const, _, kept = sprites.MASKS[addr]
        if [m.start() for m in re.finditer(re.escape(struct.pack('>I', addr)), stock)] != [const - BASE]:
            raise SystemExit(f'!! références imprévues vers le masque {addr:#x}')
        writes.append({'off': addr - BASE, 'old': stock[addr - BASE:addr - BASE + len(code)].hex(), 'new': code.hex()})
        writes.append(sprites.redirect_write(addr))
    for va, old_hex, new_fmt, _ in HOOKS:
        new = new_fmt.format(**{n: f'{v:08x}' for n, v in syms.items()})
        old = with_sc[va - BASE:va - BASE + len(new) // 2].hex()
        if old_hex is None:
            pass
        elif old != old_hex or stock[va - BASE:va - BASE + len(new) // 2].hex() != old_hex:
            raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
        writes.append({'off': va - BASE, 'old': old, 'new': new})
    writes.sort(key=lambda w: w['off'])
    used = sum((len(c) for c in placed.values()))
    tweak = {'id': 'lfo-polarity', 'order': 67, 'name': 'Polarité du LFO : ligne Pol (BI / UNI) par piste dans le menu LFO Setup (FUNC + LFO)', 'description': ["FUNC + LFO ouvre le menu LFO Setup de l'OS : après Rst, Fde et Sph vient Pol, BI (défaut, la forme de l'OS) ou UNI pour la piste choisie ; LEVEL/DATA bascule, sauvé tout de suite.", 'UNI : la forme rendue unipolaire, (forme + 1) / 2 sous le fondu. Avec DEP positif le paramètre ne fait que monter depuis sa valeur, avec DEP négatif que descendre. EXP et RMP, déjà unipolaires, ne changent pas. WAVE garde ses sept formes.', "Réglage : octet 9 de l'enregistrement de Mod Settings (0x404e9b80 ; masque des pistes + 1), sauvé avec ceux de la machine (pas dans le son). MIDI : NRPN 1:56 sur le canal FX, valeur = le masque (bit 0 = T1), sauvé 0,5 s après par sc_tick du sidechain.", 'Coût : environ 10 instructions par piste et par bloc dans les LFO (notes/81 §1).', f'Code : {used} o dans {len(placed)} masques de sprites libérés. Généré par tools/gen_lfo_polarity.py, notes/81.'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'requires': ['mod-settings', 'sidechain'], 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
    return (tweak, syms)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True, help='model-cycles_OS1.13.syx officiel')
    ap.add_argument('--check', action='store_true', help='vérifie que le JSON versionné correspond')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    if build.sha(stock) != json.loads((DEV / 'device.json').read_text(encoding='utf-8'))['section_sha256']:
        raise SystemExit("!! ce n'est pas le MAIN OS 1.13 officiel")
    tweak, _ = build_tweak(stock)
    ms = json.loads(MS.read_text(encoding='utf-8'))
    sc, _ = sidechain()
    build.apply_writes(stock, [ms, sc, tweak])
    text = json.dumps(tweak, indent=1, ensure_ascii=False) + '\n'
    print('  ' + tweak['description'][-1])
    if args.check:
        ok = OUT.exists() and OUT.read_text(encoding='utf-8') == text
        print(f"  {OUT.name} {('est à jour' if ok else 'NE CORRESPOND PAS (autre compilateur ?)')}")
        raise SystemExit(0 if ok else 1)
    OUT.write_text(text, encoding='utf-8')
    print(f"  écrit : {OUT.relative_to(HERE.parent)} ({len(tweak['writes'])} écritures)")
if __name__ == '__main__':
    main()
