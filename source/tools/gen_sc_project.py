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
SRC = HERE / 'machines' / 'sc_project'
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
OUT = DEV / '65-sidechain-project.json'
MS = DEV / '12-mod-settings.json'
SC = DEV / '63-sidechain.json'
BASE = gx.BASE
CROSS = os.environ.get('M68K_ELF_CROSS', 'm68k-elf-')
CANDIDATES = (1075380612, 1075218612, 1075222736, 1075214808, 1075215016)
HOOKS = ((1074116806, OS('5b4c6:6:7cb5c8970fd29fc7'), '4eb9{sp_load}', "lecture du projet 0x4005b894 : jsr 0x4005b3b4 (pc-relatif) ; addq.l #8,sp -> jsr sp_load (la lecture d'origine, puis les octets du sidechain du bloc de réglages du projet)"), (1074117170, OS('333e:6:6c29c4c51f8fff52'), '4eb9{sp_save}', 'écriture du projet 0x4005ba0a : jsr 0x4008f1f0 (copie des 64 o du bloc de réglages) -> jsr sp_save (la copie, puis les octets du sidechain en +40..+49)'))
SYMBOLS = ('sp_save', 'sp_load', 'sp_put', 'sp_get')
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

def compile_sp(syms_ms, syms_sc):
    defs = [f"-DSC_LOAD={syms_sc['sc_load']:#x}"]
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        objs = [d / 'sc_project.o', d / 'sp_hooks.o']
        gx.run([CROSS + 'gcc', *CFLAGS, *defs, '-c', str(SRC / 'sc_project.c'), '-o', str(objs[0])])
        gx.run([CROSS + 'gcc', '-mcpu=54418', *defs, '-c', str(SRC / 'sp_hooks.S'), '-o', str(objs[1])])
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
        ld, elf = (d / 'sp.ld', d / 'sp.elf')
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
    placed, syms = compile_sp(syms_ms, syms_sc)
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
        writes.append({'off': va - BASE, 'old': old, 'new': new})
    writes.sort(key=lambda w: w['off'])
    used = sum((len(c) for c in placed.values()))
    tweak = {'id': 'sidechain-project', 'order': 65, 'name': "Sidechain gardé avec le projet : ses réglages s'enregistrent et se rechargent avec chaque projet", 'description': ["Quand l'OS écrit le projet, les six réglages du sidechain (SC Src, Duck T1..T6, SC Depth, SC Atk, SC Hold, SC Rel) vont dans le bloc de réglages du projet (+40..+49 : « SC », version, les six octets, somme), que l'OS écrit tel quel et dont il ne relit pas ces octets.", "Quand l'OS relit un projet, ils reviennent dans SETTINGS › CONFIG › Mods et le sidechain les applique ; un projet enregistré sans eux (avant le mod) se charge sidechain sur OFF, réglages par défaut.", 'Trk Trig et USB Audio restent des réglages de la machine.', f'Code : {used} o dans {len(placed)} masques de sprites libérés. Généré par tools/gen_sc_project.py, notes/86.'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'requires': ['mod-settings', 'sidechain'], 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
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
