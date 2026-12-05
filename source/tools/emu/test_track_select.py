import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import contextlib
import io
import json
import pathlib
import struct
import sys
from unicorn import UC_HOOK_CODE
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import gen_track_select as G
import probe_chord_pads as P
import seqrig as S
import sprites
import test_mod_settings as M
import os_file as T
DEV = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13'
BASE = build.BASE
REC = 1078893440
FAIL = []
NONE = 4294967295

def check(ok, msg):
    print(('  ok    ' if ok else '  ÉCHEC ') + msg, flush=True)
    if not ok:
        FAIL.append(msg)
    return ok

def record(trk=None, usb=1, sc=(2, 42, 10, 3, 4, 5), damaged=False):
    rec = bytearray(b'MODS' + bytes([1, usb]) + bytes(sc) + bytes(4))
    rec[12] = 0 if trk is None else trk + 1
    rec[15] = 90 + sum(rec[4:15]) & 255
    if damaged:
        rec[15] ^= 1
    return bytes(rec)

def session(img, rec):
    rig = P.Rig(img)
    rig.uc.mem_write(REC, rec)
    odd = []
    rig.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: odd.append(a) if a & 1 else None)
    out = []
    for pressed, pad, down in ((set(), p, d) for p in range(1, 7) for d in (True, False)):
        rig.pressed = pressed
        rig.event(pad, down)
        out.append((tuple(sorted(pressed)), pad, down, list(rig.calls), rig.held(pad)))
    for pressed, pad in (({2}, 3), ({4}, 2), ({2, 4}, 2)):
        for down in (True, False):
            rig.pressed = pressed
            rig.event(pad, down)
            out.append((tuple(sorted(pressed)), pad, down, list(rig.calls), rig.held(pad)))
    rig.pressed = set()
    if odd or rig.bad:
        out.append(('odd', odd[:4], rig.bad[:4]))
    return out

def pad_tests(stock, img):
    print('1. pads (vrai consommateur 0x4001d180)')
    ref = session(stock, bytes(16))
    for name, rec in (('sans enregistrement', bytes(16)), ('enregistrement abîmé', record(1, damaged=True)), ('Trk Trig ON', record(0)), ('Trk Trig ON par défaut (octet 0)', record(None))):
        got = session(img, rec)
        check(got == ref, f"{name} : mêmes appels que l'OS ({len(ref)} événements : T1..T6, TRK + T3, RETRIG + T2, TRK + RETRIG + T2)")
    got = session(img, record(1))
    plain = [g for g in got[:12]]
    ok = all((c == [('select', (pad - 1,))] and held == NONE for _, pad, down, c, held in plain if down)) and all((c == [] for _, pad, down, c, held in plain if not down))
    check(ok, 'Trk Trig OFF, T1..T6 : la piste choisie, aucune note, rien de gardé ; relâchement : aucune fin de note')
    trk_on, trk_off = (got[12], got[13])
    check(trk_on[3] == [('select', (2,)), ('on', (2, 62, 100, 64, 0, NONE, NONE))] and trk_on[4] == 62 and (trk_off[3] == [('off', (2, 62, 64))]) and (trk_off[4] == NONE), f'Trk Trig OFF, TRK + T3 : choisie et jouée (note 62), fin de note au relâchement : {trk_on[3]} {trk_off[3]}')
    rt_on, rt_off = (got[14], got[15])
    check(rt_on[3] == [('select', (1,))] and rt_off[3] == [], f'Trk Trig OFF, RETRIG + T2 : choisie sans note : {rt_on[3]}')
    both_on, both_off = (got[16], got[17])
    check(both_on[3] == [('select', (1,)), ('on', (1, 61, 100, 64, 0, NONE, 7))] and both_off[3] == [('off', (1, 61, 64))], f"Trk Trig OFF, TRK + RETRIG + T2 : jouée avec la vitesse de retrig (comme RETRIG + T2 dans l'OS) : {both_on[3]}")
    ref_rt = ref[14]
    check(ref_rt[3] == both_on[3], "  … et c'est bien l'appel de l'OS pour RETRIG + T2")
    check(len(got) == 18, 'aucun PC impair, aucun accès hors mémoire')

def menu_tests(img, ts, sc, ms, png, runtimes=()):
    print('2. menu (le vrai Config Menu)')
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    u = M.UI(img)
    for dest, data in runtimes:
        S.ensure_map(u.uc, dest & ~4095, len(data) + (dest & 4095) + 1048575 & ~1048575)
        u.uc.mem_write(dest, data)
    tgt = u.u32(1073990044)
    check(u.u32(1073990042) >> 16 == 20217 and tgt == ts['ts_cfg_tail'] and (u.u32(tgt - 8) == 1297040467) and (u.u32(tgt - 4) == sc['sc_tick']), '0x4003c99a : jmp ts_cfg_tail, précédé de « MODS » et de sc_tick comme sc_cfg_tail')
    for _ in range(2):
        cfg = u.alloc(M.CFG_SIZE)
        u.call(M.CFG_CTOR, cfg)
    labels = [u.label(i) for i in u.items(cfg)]
    page = u.u32(s['page_h']) - 56
    items = u.items(page)
    plabels = [u.label(i) for i in items]
    want = ['USB Out', 'SC Src', 'SC Amt', 'SC Atk', 'SC Hold', 'SC Rel'] + [f'Duck T{t}' for t in range(1, 7)] + ['Trk Trg']
    check(not u.bad and labels[-1] == 'Mods' and (plabels == want) and all((len(x) <= 8 for x in plabels[1:])), f'Config Menu construit deux fois : page {plabels}')
    saves = []
    u.hooks[1074022840] = lambda a: saves.append(1)
    seen = []
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: seen.append(struct.unpack('>9I', uc.mem_read(uc.reg_read(M.mk.UC_M68K_REG_A7) + 4, 36))), begin=1074207760, end=1074207760)
    st, clo = (u.alloc(16), u.alloc(4))
    u.w32(st, clo)
    it = items[-1]

    def show():
        seen.clear()
        u.call(ts['ts_draw'], st, it, M.CANVAS, 100, 40)
        return u.cstr(seen[-1][7])
    shots = []
    u.uc.mem_write(REC, bytes(16))
    v0 = show()
    u.uc.mem_write(REC, record(None))
    before = bytes(u.uc.mem_read(REC, 16))
    v1 = show()
    u.move(page, len(items) - 1)
    shots.append(u.draw(page))
    u.call(ts['ts_press'], st, it)
    after = bytes(u.uc.mem_read(REC, 16))
    v2 = show()
    shots.append(u.draw(page))
    check(v0 == 'ON' and v1 == 'ON' and (v2 == 'OFF') and (len(saves) == 1) and (after[:12] == before[:12]) and (after[12] == 2) and (after[15] == 90 + sum(after[4:15]) & 255) and (u.call(ts['ts_quiet']) == 1), f'ON par défaut, LEVEL/DATA : {v2}, sauvé une fois, USB et sidechain inchangés, enregistrement valide')
    u.call(ts['ts_press'], st, it)
    v3 = show()
    check(v3 == 'ON' and len(saves) == 2 and (u.uc.mem_read(REC, 16)[12] == 1) and (u.call(ts['ts_quiet']) == 0), f'encore : {v3}, sauvé')
    u.uc.mem_write(REC, bytes(16))
    u.call(ts['ts_press'], st, it)
    rec = bytes(u.uc.mem_read(REC, 16))
    check(rec[:4] == b'MODS' and rec[12] == 2 and (rec[5:12] == bytes(7)) and (u.call(ts['ts_quiet']) == 1), 'sans enregistrement : LEVEL/DATA en crée un valide, Trk Trig OFF, le reste aux défauts')
    if png:
        out = pathlib.Path(png)
        out.mkdir(parents=True, exist_ok=True)
        M.MB.png(out / 'track-select.png', shots, scale=4)
        print(f"  images : {out / 'track-select.png'}")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks du firmware (menu et écritures)')
    ap.add_argument('--syntakt')
    ap.add_argument('--png')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in DEV.glob('[0-9]*.json')}
    load = lambda i: json.loads(files[i].read_text(encoding='utf-8'))
    tw = json.loads(G.OUT.read_text(encoding='utf-8'))
    ms, sct = (load('mod-settings'), load('sidechain'))
    ts = {k: int(v, 16) for k, v in tw['symbols'].items()}
    sc = {k: int(v, 16) for k, v in sct['symbols'].items()}
    others = [load(i) for i in args.others.split(',') if i and i not in ('mod-settings', 'sidechain', 'track-select')]
    print('0. écritures')
    base = bytes(build.apply_writes(stock, [ms, sct])[0])
    bad = [w['off'] + BASE for w in tw['writes'] if base[w['off']:w['off'] + len(w['new']) // 2].hex() != w['old']]
    check(not bad, f"octets d'origine des {len(tw['writes'])} écritures (par-dessus Mod Settings et le sidechain)")
    masks = [w['off'] + BASE for w in tw['writes'] if w['off'] + BASE in sprites.MASKS]
    ok = all((stock[va - BASE:va - BASE + sprites.MASKS[va][0]] == stock[sprites.MASKS[va][3] - BASE:sprites.MASKS[va][3] - BASE + sprites.MASKS[va][0]] and stock.count(struct.pack('>I', va)) == 1 for va in masks))
    check(ok and len(masks) == len(tw['writes']) // 2 - 1, f'{len(masks)} masques, chacun identique au masque gardé, désigné une seule fois, redirigé')
    check(all((a % 2 == 0 for a in ts.values())), 'symboles de code à des adresses paires')
    with contextlib.redirect_stdout(io.StringIO()):
        build.check_conflicts(others + [ms, sct, tw])
    full = sorted(others + [ms, sct, tw], key=lambda t: t['order'])
    print(f"firmware : {', '.join((t['id'] for t in full))}")
    with contextlib.redirect_stdout(io.StringIO()):
        pl, _ = build.build_payload(full, stock, args.syntakt)
    img_full = bytes(build.apply_writes(stock, full)[0]) + pl
    pad_tests(stock, bytes(build.apply_writes(stock, full)[0]))
    st_img = None
    if any(('syntakt' in t.get('append', {}) for t in full)):
        import os_dsp
        st_img = os_dsp.dsp_image(args.syntakt)
    rt = [(int(t['append']['dest'], 16), build.payload_runtime(t, stock, st_img)) for t in full if t.get('append')]
    menu_tests(img_full, ts, sc, ms, args.png, rt)
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
