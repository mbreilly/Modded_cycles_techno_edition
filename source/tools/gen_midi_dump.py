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
SRC = HERE / 'machines' / 'midi_dump'
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
OUT = DEV / '68-midi-dump.json'
BASE = gx.BASE
CROSS = os.environ.get('M68K_ELF_CROSS', 'm68k-elf-')
CANDIDATES = (1075209872, 1075198776, 1075198352, 1075198144, 1075196132, 1075194548, 1075187100, 1075147724, 1075356944)
NEEDS = ('mod-settings', 'sidechain', 'track-select', 'machine-click', 'lfo-polarity', 'cpu-monitor')
SYMBOLS = ('md_nrpn', 'md_tick', 'md_run', 'md_step', 'md_go', 'md_rx', 'md_load', 'md_one')
NRPN_HOOK = 1074276790
LOAD_HOOK = 1073825930

def needed():
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in DEV.glob('[0-9]*.json')}
    return {i: json.loads(files[i].read_text(encoding='utf-8')) for i in NEEDS}

def sym(t, name):
    return int(t['symbols'][name], 16)

def pack(secs):
    room = {m: sprites.MASKS[m][0] for m in CANDIDATES}
    used = dict.fromkeys(CANDIDATES, 0)
    order = sorted(secs, key=lambda x: (-x[1], x[0]))
    out = {}

    def place(i):
        if i == len(order):
            return True
        name, size = order[i]
        for m in CANDIDATES:
            at = used[m] + 3 & ~3
            if at + size <= room[m]:
                old = used[m]
                used[m] = at + size
                out.setdefault(m, []).append(name)
                if place(i + 1):
                    return True
                out[m].pop()
                used[m] = old
        return False
    if not place(0):
        raise SystemExit(f'!! les sections ne tiennent pas dans les masques : {order}')
    return {m: ns for m, ns in out.items() if ns}

def compile_md(defs):
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        objs = [d / 'midi_dump.o']
        gx.run([CROSS + 'gcc', '-mcpu=54418', *defs, '-c', str(SRC / 'midi_dump.S'), '-o', str(objs[0])])
        secs = []
        for o in objs:
            for name, size, _, _ in glp.sections(o):
                secs.append((name, size))
        names = [n for n, _ in secs]
        if len(set(names)) != len(names):
            raise SystemExit(f'!! sections en double : {names}')
        placed = pack(secs)
        script = ['SECTIONS {']
        for i, (mask, ns) in enumerate(sorted(placed.items())):
            script.append(f'  .m{i} {mask:#x} : {{ ' + ' '.join((f'. = ALIGN(4); *({n})' for n in ns)) + ' }')
        script += ['  /DISCARD/ : { *(.text) *(.data) *(.bss) *(.comment) *(.note*) }', '}']
        ld, elf = (d / 'md.ld', d / 'md.elf')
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
    tw = needed()
    under = bytes(build.apply_writes(stock, sorted(tw.values(), key=lambda t: t['order']))[0])
    pol_nrpn, sc_tick = (sym(tw['lfo-polarity'], 'pol_nrpn'), sym(tw['sidechain'], 'sc_tick'))
    tick_at = sym(tw['machine-click'], 'mc_cfg_tail') - 4
    defs = [f'-DPOL_NRPN={pol_nrpn:#x}', f'-DSC_TICK={sc_tick:#x}', f"-DCM_BLK={sym(tw['cpu-monitor'], 'cm_blk'):#x}"]
    placed, syms = compile_md(defs)
    writes = []
    for addr, code in sorted(placed.items()):
        size, const, _, kept = sprites.MASKS[addr]
        if [m.start() for m in re.finditer(re.escape(struct.pack('>I', addr)), stock)] != [const - BASE]:
            raise SystemExit(f'!! références imprévues vers le masque {addr:#x}')
        writes.append({'off': addr - BASE, 'old': stock[addr - BASE:addr - BASE + len(code)].hex(), 'new': code.hex()})
        writes.append(sprites.redirect_write(addr))
    hooks = ((1073787970, '4ef9' + f'{pol_nrpn:08x}', '4ef9' + f"{syms['md_nrpn']:08x}"), (tick_at, f'{sc_tick:08x}', f"{syms['md_tick']:08x}"), (NRPN_HOOK, OS('825b6:6:ff27ab03270ead0f'), '4ef9' + f"{syms['md_rx']:08x}"), (LOAD_HOOK, OS('d00:8:4c0570fc6ef06825'), '4ef9' + f"{syms['md_load']:08x}" + '4e71'))
    for va, old, new in hooks:
        if under[va - BASE:va - BASE + len(old) // 2].hex() != old:
            raise SystemExit(f'!! {va:#x} : octets inattendus (lfo-polarity, machine-click, autre mod ?)')
        writes.append({'off': va - BASE, 'old': old, 'new': new})
    writes.sort(key=lambda w: w['off'])
    used = sum((len(c) for c in placed.values()))
    tweak = {'id': 'midi-dump', 'order': 68, 'name': 'GET du greffon : NRPN 1:57 sur le canal FX, la machine renvoie tous les paramètres du projet chargé', 'description': ["NRPN 1:57 reçu sur le canal FX (n'importe quelle valeur) : la machine renvoie, piste par piste, la valeur de chaque paramètre par le CC de son potard, sur le canal de la piste (machine, paramètres et paramètres de plus, filtre, effet de piste, mix, Note, Chance, Swing, LFO, Level CC 95, Mute CC 94), puis sur le canal FX Delay et Reverb (CC 85..88), le sidechain (NRPN 1:50..1:55) et Pol (1:56), enfin NRPN 1:58 = 0 (fin). Un groupe tous les 75 blocs audio (50 ms) ; environ 0,4 s en tout.", "Envoyé même si ENCODER DEST est sur INT (la demande vient du greffon) ; rien sur un canal OFF ni tant qu'aucun projet n'est chargé. Rien n'est changé sur la machine.", "Une machine chargée depuis l'écran MACHINES (0x4001488a) : 100 ms après la dernière, la piste est envoyée seule de la même façon (machine CC 70 d'abord, puis ses paramètres), pour que le greffon la suive.", "L'OS jette les NRPN reçus (0x400829b6 : jmp 0x4000ecb6, qui ne fait rien) : ceux du canal FX vont désormais à la méthode NRPN des effets (0x4000b442), ce qui fait aussi marcher par MIDI USB 2CH/6CH (1:47), le sidechain (1:50..1:55), Pol (1:56) et les NRPN des échantillons.", "Accroché derrière lfo-polarity (0x4000b442 : pol_nrpn -> md_nrpn, qui rend la main à pol_nrpn) et machine-click (pointeur d'horloge avant mc_cfg_tail : sc_tick -> md_tick, qui appelle sc_tick d'abord).", f'Code : {used} o dans {len(placed)} masques de sprites libérés. Généré par tools/gen_midi_dump.py, notes/94.'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'requires': list(NEEDS), 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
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
    build.apply_writes(stock, sorted(needed().values(), key=lambda t: t['order']) + [tweak])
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
