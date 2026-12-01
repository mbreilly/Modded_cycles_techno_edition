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
SRC = HERE / 'machines' / 'sidechain'
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
OUT = DEV / '63-sidechain.json'
MS = DEV / '12-mod-settings.json'
BASE = gx.BASE
CROSS = os.environ.get('M68K_ELF_CROSS', 'm68k-elf-')
CANDIDATES = (1075251928, 1075256264, 1075259640, 1075286336, 1075333512, 1075336776, 1075337208, 1075247056, 1075248480, 1075258640, 1075284104, 1075288608, 1075291348, 1075328984, 1075343776, 1075353656, 1075356944, 1075363016, 1075378572, 1075378820, 1075379068, 1075382180, 1075382812, 1075399380, 1075403388, 1075095696, 1075096116, 1075097476, 1075097692, 1075099060, 1075099524, 1075111432, 1075130248, 1075157508, 1075157724, 1075165216, 1075167012, 1075169700, 1075182444, 1075186324, 1075189672, 1075189888, 1075194332, 1075198560, 1075214592, 1075215016, 1075217472, 1075218612, 1075222736, 1075147724, 1075187100, 1075194548, 1075196132, 1075198144, 1075198352, 1075198776, 1075209872, 1075214808, 1075215232, 1075219532, 1075220404, 1075289240, 1075339624, 1075391012, 1075382428)
HOOKS = ((1073990042, None, '4ef9{sc_cfg_tail}', 'fin du constructeur du Config Menu : jmp cfg_tail (Mod Settings) -> jmp sc_cfg_tail, qui fait ce que fait cfg_tail puis ajoute nos lignes ; « MODS » et mods_tick restent juste avant la cible (cm_mods du moniteur CPU)'), (1073787970, None, '4ef9{sc_nrpn}4e71', 'méthode NRPN du canal FX : jmp nrpn_fx ; nop (Mod Settings) -> jmp sc_nrpn ; nop (1:50..1:55, puis nrpn_fx)'), (1074108508, OS('5945c:6:40958e82f29331e3'), '4eb9{sc_post}', 'fonction audio 0x4005979e, après le filtre de piste (0x40059852) : jsr 0x40056ea8 -> jsr sc_post (sc_run sur les tampons des pistes, puis 0x40056ea8)'))
SYMBOLS = ('sc_cfg_tail', 'sc_post', 'sc_nrpn', 'sc_midi', 'sc_tick', 'sc_run', 'sc_load', 'sc_press', 'sc_change', 'sc_draw', 'sc_menu_add', 'S', 'sc_labels')
CFLAGS = [f for f in gx.CFLAGS]

def mod_settings():
    ms = json.loads(MS.read_text(encoding='utf-8'))
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    tail = s['cfg_tail']
    for w in ms['writes']:
        at = w['off'] + BASE
        new = bytes.fromhex(w['new'])
        if at <= tail < at + len(new):
            code = new[tail - at:tail - at + 8]
            if code[:4] != bytes.fromhex(OS('29ee:4:802aae5d36cd4318')):
                raise SystemExit(f'!! cfg_tail de Mod Settings inattendu : {code.hex()}')
            s['mods_menu_add'] = struct.unpack('>I', code[4:8])[0]
            return (ms, s)
    raise SystemExit('!! cfg_tail introuvable dans 12-mod-settings.json')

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

def compile_sc(syms_ms):
    defs = [f"-DPAGE_H={syms_ms['page_h']:#x}", f"-DMODS_TICK={syms_ms['mods_tick']:#x}", f"-DMODS_MENU_ADD={syms_ms['mods_menu_add']:#x}", f"-DNRPN_FX={syms_ms['nrpn_fx']:#x}"]
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        objs = [d / 'sidechain.o', d / 'sc_hooks.o']
        gx.run([CROSS + 'gcc', *CFLAGS, *defs, '-c', str(SRC / 'sidechain.c'), '-o', str(objs[0])])
        gx.run([CROSS + 'gcc', '-mcpu=54418', *defs, '-c', str(SRC / 'sc_hooks.S'), '-o', str(objs[1])])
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
        ld, elf = (d / 'sc.ld', d / 'sc.elf')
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
    ms, syms_ms = mod_settings()
    with_ms, _ = build.apply_writes(stock, [ms])
    with_ms = bytes(with_ms)
    placed, syms = compile_sc(syms_ms)
    writes = []
    for addr, code in sorted(placed.items()):
        size, const, _, kept = sprites.MASKS[addr]
        if [m.start() for m in re.finditer(re.escape(struct.pack('>I', addr)), stock)] != [const - BASE]:
            raise SystemExit(f'!! références imprévues vers le masque {addr:#x}')
        writes.append({'off': addr - BASE, 'old': stock[addr - BASE:addr - BASE + len(code)].hex(), 'new': code.hex()})
        writes.append(sprites.redirect_write(addr))
    for va, old_hex, new_fmt, _ in HOOKS:
        new = new_fmt.format(**{n: f'{v:08x}' for n, v in syms.items()})
        old = with_ms[va - BASE:va - BASE + len(new) // 2].hex()
        if old_hex is None:
            if old == stock[va - BASE:va - BASE + len(new) // 2].hex() or old[:4] != '4ef9':
                raise SystemExit(f"!! {va:#x} : Mod Settings n'y a pas son jmp")
        writes.append({'off': va - BASE, 'old': old, 'new': new})
    writes.sort(key=lambda w: w['off'])
    used = sum((len(c) for c in placed.values()))
    tweak = {'id': 'sidechain', 'order': 63, 'name': 'Sidechain : une piste source baisse le volume des pistes choisies à chacun de ses trigs', 'description': ['SETTINGS › CONFIG › Mods, onze lignes après USB Audio : SC Src (OFF, T1..T6), SC Depth (0..100 %, 80 par défaut), SC Atk (0..50 ms), SC Hold (0..160 ms), SC Rel (10..800 ms), Duck T1..T6 (ON / OFF, SRC pour la source). LEVEL/DATA sur une valeur : édition (la molette la change), encore : sauvée.', 'À chaque trig de la source, une enveloppe attaque / maintien / relâchement baisse le gain des pistes choisies (la source jamais), en rampe sur chaque bloc de 32 trames, après le filtre de piste et avant le mixeur (niveau, panoramique, envois). Une piste coupée (mute) ne déclenche rien.', "Réglages : octets 1..6 de l'enregistrement de Mod Settings (0x404e9b80), sauvés avec ceux de la machine. Source sur OFF : aucune trame touchée (la sortie est celle de l'OS).", "MIDI, canal FX, valeur = MSB du NRPN : 1:50 SC Src (0 OFF, 1..6 T1..T6), 1:51 pistes baissées (masque 0..63, bit 0 = T1), 1:52 profondeur en % (0..100, par 5), 1:53 attaque, 1:54 maintien, 1:55 relâchement (index dans leur liste) ; hors plage : ignoré. Appliqué tout de suite, sauvé 0,5 s après le dernier changement par l'horloge de l'interface du moniteur CPU (sans lui : appliqué, pas sauvé).", 'Piste sélectionnée vers le plug-in : CC 119 = 0..5 (T1..T6) sur le canal FX, envoyé par la même horloge quand la piste ou le canal FX change, par les sorties MIDI réglées (notes/81 §2.7).', 'Coût : au plus 2 525 instructions par bloc (2,3 %) quand cinq pistes sont baissées ; source sur OFF, environ 140 (0,13 %) (notes/81 §2).', f'Code : {used} o dans {len(placed)} masques de sprites libérés. Généré par tools/gen_sidechain.py, notes/81.'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'requires': ['mod-settings'], 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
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
    ms, _ = mod_settings()
    build.apply_writes(stock, [ms, tweak])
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
