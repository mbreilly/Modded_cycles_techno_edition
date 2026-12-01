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
import machine_list as ML
import sprites
import os_file as T
SRC = HERE / 'machines' / 'machine_click'
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
OUT = DEV / '66-machine-click.json'
MS = DEV / '12-mod-settings.json'
SC = DEV / '63-sidechain.json'
TS = DEV / '64-track-select.json'
BASE = gx.BASE
CROSS = os.environ.get('M68K_ELF_CROSS', 'm68k-elf-')
CANDIDATES = (1075333128, 1075333880, 1075334264, 1075362632, 1075328008, 1075325368, 1075300732, 1075378188, 1075095696, 1075096116, 1075097476, 1075097692, 1075099060, 1075099524, 1075363016, 1075378572, 1075378820, 1075379068, 1075111432, 1075130248, 1075157508, 1075157724, 1075165216, 1075167012, 1075356944)
VT = 1074886936
HOOKS = ((1073990042, None, '4ef9{mc_cfg_tail}', 'fin du constructeur du Config Menu : jmp ts_cfg_tail (Trk Trig) -> jmp mc_cfg_tail, qui fait ce que fait ts_cfg_tail puis ajoute notre ligne ; « MODS » et sc_tick restent juste avant la cible (cm_mods du moniteur CPU)'), (1074406064, OS('f946:8:99d3ea39411187aa'), '4ef9{mc_ctor}4e71', "constructeur de l'écran MACHINES (DrumSelect) : lea -36(sp),sp ; movem.l d2-d3/a2-a4,(sp) -> jmp mc_ctor ; nop (plus de machine montrée à chaque ouverture)"), (1074406860, OS('a21cc:6:8488f798a49207e5'), '4ef9{mc_show}', "dessin de l'écran MACHINES, hors verrou : movea.l (a3),a0 ; pea 0x29 -> jmp mc_show (la machine lue par l'OS, remplacée par celle du « > » tant qu'elle n'est pas chargée)"), (1074742218, OS('50a2:8:aafc8f979f6aeb11'), '4ef9{mc_dtor}4e71', 'destructeur de DrumSelect (ses quatre destructeurs y passent) : lea -16(sp),sp ; movem.l d2/a2-a4,(sp) -> jmp mc_dtor ; nop (un écran MACHINES ouvert de moins, Mach Knb)'), (1074264820, OS('1f58:6:9eab14ed9d527816'), '4ef9{mk_held}', "« touche logique tenue ? » : move.l d2,-(sp) ; move.l 8(sp),d0 -> jmp mk_held (code 5 = MACHINES, que l'OS ne demande jamais : 1 tant qu'un écran MACHINES est ouvert, Mach Knb ON, ou la couche de PUNCH allumée)"), (1073857198, OS('1beae:8:e164661021f6b5fa'), '4ef9{pk_hook}4e71', "PUNCH (code 6) sur la page des paramètres : move.l d3,-(sp) ; jsr 0x400724a0 -> jmp pk_hook ; nop (appui long : PUNCH ; deux appuis : la couche des potards ; Pnch Knb OFF et FUNC + PUNCH : l'OS)"), (1073857318, OS('1bd40:8:dd2eb0ca5369c112'), '4ef9{gk_hook}4e71', "GATE (code 7) sur la page des paramètres : move.l d3,-(sp) ; jsr 0x40072434 -> jmp gk_hook ; nop (deux appuis : la couche de l'EQ master, notes/101 ; appui long : GATE ; FUNC + GATE : l'OS)"), (1073859582, OS('1c7fe:8:f7fddeefeac300af'), '4ef9{pk_frame}4e71', "image des LED de la page des paramètres : link.w fp,#-60 ; movem.l d2-d7/a2-a5,(sp) -> jmp pk_frame ; nop (la LED de PUNCH clignote, état 3 de l'OS, tant que la couche est allumée)"), (1073766178, OS('5b22:10:ba6c62eb34886875'), '2f024eb9{pk_flash}588f', "clignotement de l'OS (2 Hz) : pea 6 ; move.l d2,-(sp) ; jsr (a3) ; addq.l #8,sp -> move.l d2,-(sp) ; jsr pk_flash ; addq.l #4,sp (la LED de PUNCH pendant la couche : un passage sur deux, 1 Hz)"))
POINTERS = ((VT + 16, 1074407724, 'mc_key', "touches : un appui sur LEVEL/DATA charge la machine montrée, puis l'OS"), (VT + 24, 1074406602, 'mc_render', "dessin : celui de l'OS, puis la boîte inversée de la machine chargée"), (VT + 76, 1074407604, 'mc_enc', 'potards : LEVEL/DATA déplace le « > » sans rien charger'), (VT + 96, 1074407718, 'mc_enc_th', 'relais de la 2e table vers les potards'))
SYMBOLS = ('mc_cfg_tail', 'mc_ctor', 'mc_show', 'mc_enc_th', 'mc_enc', 'mc_key', 'mc_render', 'mc_shown', 'mc_on', 'mc_press', 'mc_draw', 'mc_menu_add', 'mc_cur', 'mc_dtor', 'mk_held', 'mk_on', 'mc_open', 'mk_layer', 'pk_on', 'pk_key', 'pk_led', 'pk_hook', 'pk_frame', 'kl_press', 'kl_draw', 'pk_layer', 'pk_flash', 'gk_key', 'gk_hook', 'gk_layer')
CONFLICTS = ['model-tg', 'model-tg-st']
CFLAGS = [f for f in gx.CFLAGS]

def sidechain():
    sc = json.loads(SC.read_text(encoding='utf-8'))
    return (sc, {k: int(v, 16) for k, v in sc['symbols'].items()})

def track_select():
    ts = json.loads(TS.read_text(encoding='utf-8'))
    return (ts, {k: int(v, 16) for k, v in ts['symbols'].items()})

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

def compile_mc(syms_ms, syms_sc, syms_ts):
    defs = [f"-DPAGE_H={syms_ms['page_h']:#x}", f"-DMODS_MENU_ADD={syms_ms['mods_menu_add']:#x}", f"-DSC_MENU_ADD={syms_sc['sc_menu_add']:#x}", f"-DSC_TICK={syms_sc['sc_tick']:#x}", f"-DTS_MENU_ADD={syms_ts['ts_menu_add']:#x}"] + [f'-DML_{k}={getattr(ML, k)}' for k in ('ROWS', 'Y0', 'DY', 'X_NAME', 'X_ARROW')]
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        objs = [d / 'machine_click.o', d / 'mc_hooks.o']
        gx.run([CROSS + 'gcc', *CFLAGS, *defs, '-c', str(SRC / 'machine_click.c'), '-o', str(objs[0])])
        gx.run([CROSS + 'gcc', '-mcpu=54418', *defs, '-c', str(SRC / 'mc_hooks.S'), '-o', str(objs[1])])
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
        ld, elf = (d / 'mc.ld', d / 'mc.elf')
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
    ts, syms_ts = track_select()
    with_ts, _ = build.apply_writes(stock, [ms, sc, ts])
    with_ts = bytes(with_ts)
    placed, syms = compile_mc(syms_ms, syms_sc, syms_ts)
    writes = []
    for addr, code in sorted(placed.items()):
        size, const, _, kept = sprites.MASKS[addr]
        if [m.start() for m in re.finditer(re.escape(struct.pack('>I', addr)), stock)] != [const - BASE]:
            raise SystemExit(f'!! références imprévues vers le masque {addr:#x}')
        writes.append({'off': addr - BASE, 'old': stock[addr - BASE:addr - BASE + len(code)].hex(), 'new': code.hex()})
        writes.append(sprites.redirect_write(addr))
    for va, old_hex, new_fmt, _ in HOOKS:
        new = new_fmt.format(**{n: f'{v:08x}' for n, v in syms.items()})
        old = with_ts[va - BASE:va - BASE + len(new) // 2].hex()
        if old_hex is None:
            pass
        elif old != old_hex or stock[va - BASE:va - BASE + len(new) // 2].hex() != old_hex:
            raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
        writes.append({'off': va - BASE, 'old': old, 'new': new})
    for va, old_val, sym, _ in POINTERS:
        old = struct.pack('>I', old_val)
        writes.append({'off': va - BASE, 'old': old.hex(), 'new': struct.pack('>I', syms[sym]).hex()})
    writes.sort(key=lambda w: w['off'])
    used = sum((len(c) for c in placed.values()))
    tweak = {'id': 'machine-click', 'order': 66, 'name': "Mach Clk : sur l'écran MACHINES, LEVEL/DATA tourné montre une machine, un appui la charge ; Knob Lyr : la couche des potards de MACHINES tenu par deux appuis sur PUNCH ou par l'écran MACHINES ouvert (réglables)", 'description': ["SETTINGS › CONFIG › Mods, une ligne après Trk Trig : Mach Clk ON / OFF (LEVEL/DATA bascule, sauvé tout de suite). OFF : comme l'OS, LEVEL/DATA tourné sur l'écran MACHINES change la machine de la piste.", "ON (défaut) : LEVEL/DATA tourné déplace seulement le « > » de la liste ; la machine chargée garde sa ligne dans une boîte inversée ; un appui sur LEVEL/DATA charge la machine montrée (par la fonction de l'OS, TRK tenu : toutes les pistes du même pas, comme TRK + molette), puis l'OS ferme l'écran comme d'habitude. Fermer l'écran sans appuyer ne change rien.", "Le verrou de machine sur un trig (trig tenu + molette) garde le comportement de l'OS.", "Deuxième ligne Knob Lyr (29/10/2026) : la couche des potards (les paramètres de MACHINES tenu + potard : filtre, paramètres de plus, effets, sans tenir MACHINES ; 0x4007faf4(5), que l'OS ne demande jamais, rend 1). PUNCH (défaut) : deux appuis courts sur PUNCH l'allument / l'éteignent, la LED de PUNCH clignote (état 3 de l'OS, un éclat sur deux : 1 Hz) ; un appui long (400 ms) allume / éteint PUNCH ; FUNC + PUNCH : l'OS. MACH : tant que l'écran MACHINES est ouvert ; PUNCH comme l'OS.", "Réglages : octet 8 de l'enregistrement de Mod Settings (0x404e9b80), valeur - 1 = bits (0 Mach Clk OFF, 1 Knob Lyr MACH, 2..4 CPU Lim), sauvé avec ceux de la machine ; l'octet 9 reste à la polarité du LFO.", "Budget de CPU (30/10/2026, notes/100) : avec le firmware sans le Syntakt qui a EMPTY (jmp en 0x4005a79c, « CGX1 » et cg_tab juste avant), les machines au-delà de CPU Lim sont grisées, le « > » les saute, un appui ne les charge pas, la charge s'affiche dans le titre et la ligne CPU Lim suit Knob Lyr ; sans lui, rien ne change.", f'Code : {used} o dans {len(placed)} masques de sprites libérés. Généré par tools/gen_machine_click.py, notes/88.'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'requires': ['mod-settings', 'sidechain', 'track-select'], 'conflicts': CONFLICTS, 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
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
    ts, _ = track_select()
    build.apply_writes(stock, [ms, sc, ts, tweak])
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
