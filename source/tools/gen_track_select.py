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
SRC = HERE / 'machines' / 'track_select'
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
OUT = DEV / '64-track-select.json'
MS = DEV / '12-mod-settings.json'
SC = DEV / '63-sidechain.json'
BASE = gx.BASE
CROSS = os.environ.get('M68K_ELF_CROSS', 'm68k-elf-')
CANDIDATES = (1075381044, 1075403388, 1075339624, 1075289240, 1075220404, 1075219532, 1075215232, 1075214808, 1075222736, 1075218612)
HOOKS = ((1073990042, None, '4ef9{ts_cfg_tail}', 'fin du constructeur du Config Menu : jmp sc_cfg_tail (sidechain) -> jmp ts_cfg_tail, qui fait ce que fait sc_cfg_tail puis ajoute notre ligne ; « MODS » et sc_tick restent juste avant la cible (cm_mods du moniteur CPU)'), (1073861488, OS('1cf70:6:3179f0135dcffb28'), '4ef9{ts_pad}', 'consommateur des pads 0x4001d180, après la sélection de la piste : addq.l #4,sp ; tst.b d7 ; beq.s 0x4001d34e -> jmp ts_pad (Trk Trig OFF : TRK tenu inversé, la piste est choisie sans son)'))
SYMBOLS = ('ts_cfg_tail', 'ts_pad', 'ts_quiet', 'ts_press', 'ts_draw', 'ts_menu_add')
CFLAGS = [f for f in gx.CFLAGS]

def sidechain():
    sc = json.loads(SC.read_text(encoding='utf-8'))
    return (sc, {k: int(v, 16) for k, v in sc['symbols'].items()})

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

def compile_ts(syms_ms, syms_sc):
    defs = [f"-DPAGE_H={syms_ms['page_h']:#x}", f"-DMODS_MENU_ADD={syms_ms['mods_menu_add']:#x}", f"-DSC_MENU_ADD={syms_sc['sc_menu_add']:#x}", f"-DSC_TICK={syms_sc['sc_tick']:#x}"]
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        objs = [d / 'track_select.o', d / 'ts_hooks.o']
        gx.run([CROSS + 'gcc', *CFLAGS, *defs, '-c', str(SRC / 'track_select.c'), '-o', str(objs[0])])
        gx.run([CROSS + 'gcc', '-mcpu=54418', *defs, '-c', str(SRC / 'ts_hooks.S'), '-o', str(objs[1])])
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
        ld, elf = (d / 'ts.ld', d / 'ts.elf')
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
    sc, syms_sc = sidechain()
    with_sc, _ = build.apply_writes(stock, [ms, sc])
    with_sc = bytes(with_sc)
    placed, syms = compile_ts(syms_ms, syms_sc)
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
        writes.append({'off': va - BASE, 'old': old, 'new': new})
    writes.sort(key=lambda w: w['off'])
    used = sum((len(c) for c in placed.values()))
    tweak = {'id': 'track-select', 'order': 64, 'name': 'Trk Trig : les touches de piste choisissent la piste sans jouer son son (réglable)', 'description': ["SETTINGS › CONFIG › Mods, une ligne après celles du sidechain : Trk Trig ON / OFF (LEVEL/DATA bascule, sauvé tout de suite). ON (défaut) : comme l'OS, une touche de piste choisit la piste et joue son son.", "OFF : une touche de piste choisit seulement la piste (rien ne joue, rien n'est enregistré en direct) ; TRK tenu + touche de piste choisit et joue (l'inverse de l'OS, où TRK + piste choisit sans jouer).", "Le navigateur de sons et le mode mute gardent le comportement de l'OS (ils ne passent pas par cette branche).", "Réglage : octet 7 de l'enregistrement de Mod Settings (0x404e9b80), sauvé avec ceux de la machine.", f'Code : {used} o dans {len(placed)} masques de sprites libérés. Généré par tools/gen_track_select.py, notes/85.'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'requires': ['mod-settings', 'sidechain'], 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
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
