import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
from stock import OS
import argparse
import contextlib
import io
import json
import pathlib
import random
import re
import struct
import sys
from unicorn import UC_HOOK_CODE
import test_lfo_plus as L
from test_lfo_plus import Rig, lfo, tracks, masks_schedule, check, s32, D, A, OBJ, LFO_ST, RNG
sys.path.insert(0, str(L.HERE.parent))
import build
import gen_lfo_polarity as G
import seqrig as SR
import sprites
import test_mod_settings as M
import os_file as T
TWEAKS = L.TWEAKS
BASE = build.BASE
REC = 1078893440
SETUP_CTOR, SETUP_SIZE = (1073900364, 592)
PRESS, CHANGE, REDRAW, SAVE = (1074213532, 1074213558, 1074225282, 1074022840)
NRPN_FX = 1073787970
FAIL = L.FAIL
OLD_HOOKS = {1074338638: OS('9174e:10:9a7e9e83fe6b01c5'), 1074652824: OS('de298:4:dde98f691753dba5')}

def record(pol=None, usb=1, sc=(2, 42, 10, 3, 4, 5), trk=1, mc=1, damaged=False):
    rec = bytearray(b'MODS' + bytes([1, usb]) + bytes(sc) + bytes([trk, mc]) + bytes(2))
    rec[14] = 0 if pol is None else pol + 1
    rec[15] = 90 + sum(rec[4:15]) & 255
    if damaged:
        rec[15] ^= 1
    return bytes(rec)

def writes(stock, base, img, tweak, every, runtimes):
    syms = {k: int(v, 16) for k, v in tweak['symbols'].items()}
    check(all((base[w['off']:w['off'] + len(w['old']) // 2] == bytes.fromhex(w['old']) for w in tweak['writes'])), f"octets d'origine des {len(tweak['writes'])} écritures (par-dessus Mod Settings et le sidechain)")
    masks = [w['off'] + BASE for w in tweak['writes'] if w['off'] + BASE in sprites.MASKS]
    for mask in masks:
        size, ref, _, kept = sprites.MASKS[mask]
        same = stock[mask - BASE:mask - BASE + size] == stock[kept - BASE:kept - BASE + size]
        refs = [m.start() + BASE for m in re.finditer(re.escape(struct.pack('>I', mask)), stock)]
        check(same and refs == [ref] and (img[ref - BASE:ref - BASE + 4] == struct.pack('>I', kept)), f'masque {mask:#x} : identique au masque gardé {kept:#x}, seule référence {ref:#x}, redirigée')
    clash = []
    for t in every:
        for v in t['writes']:
            a, b = (v['off'], v['off'] + len(v['old']) // 2)
            if a + BASE == NRPN_FX and t['id'] in ('mod-settings', 'sidechain'):
                continue
            if a + BASE == NRPN_FX and 'lfo-polarity' in t.get('requires', []):
                continue
            for w in tweak['writes']:
                c, d = (w['off'], w['off'] + len(w['old']) // 2)
                if a < d and c < b and ((v['off'], v['new']) != (w['off'], w['new'])):
                    clash.append(f"{t['id']}@{a + BASE:#x}")
    check(not clash, f"aucun autre tweak n'écrit autre chose sur ces octets ({len(every)} tweaks) {clash[:4]}")
    inner = set(range(1074339036, 1074339040)) | set(range(1073901218, 1073901222)) | set(range(1073787972, 1073787976))
    tg = L.branch_targets(stock, BASE)
    for dest, data in runtimes:
        tg |= L.branch_targets(data, dest)
    hit = sorted((a for a in inner if a in tg and a & 1 == 0))
    check(not hit, f"aucun branchement ni constante de l'OS ou des charges utiles ne vise l'intérieur des instructions remplacées {[hex(a) for a in hit]}")
    check(img[syms['pol_ready'] - BASE] == 0 and img[syms['pol_mask'] - BASE] == 0, "pol_mask et pol_ready à zéro dans l'image (rechargés à chaque démarrage)")
    tm = next((int(t['symbols']['tm_fmt'], 16) for t in every if 'tm_fmt' in t.get('symbols', {}) and img[1074652824 - BASE:1074652828 - BASE] == int(t['symbols']['tm_fmt'], 16).to_bytes(4, 'big')), None)
    olds = {**OLD_HOOKS, **({1074652824: f'{tm:08x}'} if tm else {})}
    check(all((img[a - BASE:a - BASE + len(h) // 2].hex() == h for a, h in olds.items())), "WAVE : borne 0..6 (0x40091b4e) de l'OS, comme avant la première version ; formateur (0x400de698) de l'OS" + (' (ou tm_fmt du LFO Turing Machine)' if tm else ''))
    check(all((a % 2 == 0 for n, a in syms.items() if n not in ('pol_mask', 'pol_ready'))), 'symboles de code à des adresses paires')

def random_lfos(rnd, waves):
    return [lfo(rnd.randrange(32513), rnd.randrange(24), rnd.randrange(32513), rnd.randrange(33), rnd.choice(waves), rnd.randrange(32513), rnd.randrange(5), rnd.randrange(32513)) for _ in range(6)]

def identity(base_img, img, rt):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    rnd = random.Random(1)
    sched = masks_schedule(11, 600)
    same, regs, seen = (True, True, set())
    for blk in range(600):
        if blk % 100 == 0:
            l1 = random_lfos(rnd, range(7))
            base = {k: rnd.randrange(32513) for k in range(9, 23)}
            tg = tracks(l1, None, base)
        tempo = 14400 if blk < 300 else 9000
        out = []
        for r in (S, P):
            regs &= r.block(tg, tempo, sched[blk])
            out.append((r.rd(OBJ, 476), r.rd(LFO_ST, 192), r.rd(RNG, 8)))
        same &= out[0] == out[1]
        seen.add(out[1][0])
    check(same and len(seen) > 300, f'BI partout, 600 blocs : mots des pistes, état des LFO, générateur = origine ({len(seen)} états des mots différents)')
    check(regs, 'registres d2-d7/a2-a6 et pile rendus')
    check(not (S.bad or P.bad or S.asserts or P.asserts), "aucun accès hors mémoire, aucune assertion de l'OS")

def unipolar(base_img, img, rt, syms):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    cap = {'S': [], 'P': []}
    S.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: cap['S'].append((s32(u.reg_read(D[0])), u.reg_read(A[6]))), begin=1074339034, end=1074339034)
    P.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: cap['P'].append(s32(u.reg_read(D[0]))), begin=1074339040, end=1074339040)
    P.w8(syms['pol_ready'], 1)
    rnd = random.Random(7)
    sched = masks_schedule(13, 900)
    pmasks = [63, 21, 42, 1, 32, 12]
    states, outs, above, below, regs, n, uni_n = (True, True, True, True, True, 0, 0)
    for blk in range(900):
        if blk % 150 == 0:
            m = pmasks[blk // 150]
            P.w8(syms['pol_mask'], m)
            lp = random_lfos(rnd, range(7))
            for t, x in enumerate(lp):
                x['dest'] = 9 + t
                x['fade'] = 16384 if t < 3 else x['fade']
                x['dep'] = 24576 + rnd.randrange(7936) if t % 2 == 0 else rnd.randrange(8192)
                if blk // 150 < 2:
                    x['wave'] = (0, 1, 2, 3, 6, 4)[t]
            base = {k: 16128 for k in range(9, 23)}
            tg = tracks(lp, None, base)
        tempo = 14400 if blk < 450 else 9000
        cap['S'].clear()
        cap['P'].clear()
        regs &= S.block(tg, tempo, sched[blk], smooth=False)
        regs &= P.block(tg, tempo, sched[blk], smooth=False)
        st_s, st_p = (bytearray(S.rd(LFO_ST, 192)), bytearray(P.rd(LFO_ST, 192)))
        for t in range(6):
            st_s[32 * t + 20:32 * t + 24] = st_p[32 * t + 20:32 * t + 24] = bytes(4)
        states &= st_s == st_p and S.rd(RNG, 8) == P.rd(RNG, 8)
        ok = len(cap['S']) == len(cap['P']) == 6
        for t, ((s, f), p) in enumerate(zip(cap['S'], cap['P'])):
            uni = m >> t & 1 and lp[t]['wave'] not in (4, 5)
            ok &= p == (max(0, (s >> 1) + f) if uni else s)
            uni_n += bool(uni)
        outs &= ok
        for t in range(6):
            if not (m >> t & 1 and lp[t]['wave'] not in (4, 5)):
                continue
            v = L.words(P, t, [9 + t])[0]
            if lp[t]['dep'] > 16384:
                above &= v >= 16128
            elif lp[t]['dep'] < 16384:
                below &= v <= 16128
            n += 1
    check(states, "900 blocs, six masques de pistes en UNI : phases, fondus, valeurs tenues, générateur = l'origine")
    check(outs and uni_n > 1000, f"sortie à la modulation : UNI (TRI, SIN, SQR, SAW, RND) = max(0, (w >> 1) + fondu), BI et EXP, RMP = w, w et fondu de l'origine au même point ({uni_n} sorties en UNI)")
    check(above and below, f'UNI, DEP > 0 : le paramètre ne descend jamais sous sa valeur ; DEP < 0 : ne monte jamais au-dessus ({n} mesures)')
    check(regs, 'registres d2-d7/a2-a6 et pile rendus')
    check(not (S.bad or P.bad or S.asserts or P.asserts), "aucun accès hors mémoire, aucune assertion de l'OS")

def loading(img, rt, syms):
    res = []
    for name, rec, want in (('sans enregistrement', bytes(16), None), ('enregistrement abîmé', record(5, damaged=True), None), ('défaut (octet 0)', record(None), 0), ('T1 T3 T6 en UNI', record(37), 37), ('toutes en UNI', record(63), 63), ('octet hors plage', record(70), 0)):
        P = Rig(img, rt)
        P.uc.mem_write(REC, rec)
        tg = tracks(random_lfos(random.Random(5), range(7)), None, {k: 16384 for k in range(9, 23)})
        ready_at = None
        reads = [0]
        P.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: reads.__setitem__(0, reads[0] + 1), begin=syms['pol_load'], end=syms['pol_load'])
        for blk in range(40):
            P.block(tg, 14400, 0, smooth=False)
            if ready_at is None and P.r8(syms['pol_ready']):
                ready_at = blk
        mask, ready = (P.r8(syms['pol_mask']), P.r8(syms['pol_ready']))
        if want is None:
            ok = not ready and mask == 0 and (reads[0] == 240)
        else:
            ok = ready and mask == want and (ready_at <= 11) and (reads[0] <= 66)
        res.append(ok)
        check(ok and (not P.bad), f'{name} : masque {mask:#04x}, ' + ('BI, relu une fois sur 64' if want is None else f'lu au bloc {ready_at}, {reads[0]} appels de pol_load en 40 blocs'))

class Menu:

    def __init__(self, img, runtimes):
        u = self.u = M.UI(img)
        for dest, data in runtimes:
            SR.ensure_map(u.uc, dest & ~4095, len(data) + (dest & 4095) + 1048575 & ~1048575)
            u.uc.mem_write(dest, data)
        self.track, self.saves, self.redraws = (0, [], [])
        acc, vt = (u.alloc(16), u.alloc(256))
        u.w32(acc, vt)
        for k in range(64):
            u.w32(vt + 4 * k, 2533359616 + 4 * k)
            u.hooks[2533359616 + 4 * k] = lambda a: 0
        u.uc.mem_write(2533359616, b'Nu' * 2048)

        def fmt(a):
            u.uc.mem_write(a[3], b'64\x00')
            return 0
        u.hooks[2533359616 + 60] = fmt
        u.hooks.update({1074591846: lambda a: 0, 1073802128: lambda a: 0, 1073816594: lambda a: self.track, 1073802140: lambda a: 0, 1073780720: lambda a: acc, 1073787508: lambda a: 0, SAVE: lambda a: self.saves.append(1), REDRAW: lambda a: self.redraws.append(a[0]), 1074175478: lambda a: 0, 1074174864: lambda a: 0})

    def build(self):
        this = self.u.alloc(SETUP_SIZE)
        self.u.call(SETUP_CTOR, this)
        return this

def menu(img, rt, syms, png):
    print('4. menu LFO Setup (FUNC + LFO)')
    m = Menu(img, rt)
    u = m.u
    u.uc.mem_write(REC, record(None))
    views = [m.build(), m.build()]
    labels = [[u.label(i) for i in u.items(v)] for v in views]
    check(not u.bad and labels == [['Rst', 'Fde', 'Sph', 'Pol']] * 2, f'construit deux fois : {labels[0]}, {labels[1]} (une ligne Pol par construction)')
    view = views[1]
    it = u.items(view)[3]
    seen = []
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: seen.append(struct.unpack('>6I', uc.mem_read(uc.reg_read(M.mk.UC_M68K_REG_A7) + 4, 24))), begin=1074207236, end=1074207236)

    def show(track):
        m.track = track
        seen.clear()
        u.call(1074213492, it, M.CANVAS, 96, 34)
        return (u.cstr(seen[-1][5]) if seen else None, seen[-1][2:5] if seen else None)
    v_def = [show(t)[0] for t in range(6)]
    pos = show(0)[1]
    u.uc.mem_write(REC, record(5))
    v_rec = [show(t)[0] for t in range(6)]
    check(v_def == ['BI'] * 6 and v_rec == ['UNI', 'BI', 'UNI', 'BI', 'BI', 'BI'] and (tuple(pos) == (120, 34, 4)), f'valeur de la piste choisie : défaut {v_def}, enregistrement T1 T3 : {v_rec} ; texte en x + 24, drapeau 4 (comme Fde, Sph)')
    before = bytes(u.uc.mem_read(REC, 16))
    m.track = 1
    u.call(PRESS, it)
    after = bytes(u.uc.mem_read(REC, 16))
    shot_uni = None
    check(after[14] == 7 + 1 and after[:14] == before[:14] and (after[15] == 90 + sum(after[4:15]) & 255) and (m.saves == [1]) and (m.redraws == [view + 56]) and (u.uc.mem_read(syms['pol_mask'], 1)[0] == 7) and (show(1)[0] == 'UNI'), 'LEVEL/DATA, piste T2 : UNI ; masque 0x07, sauvé une fois, vue du menu redessinée, USB, sidechain, Trk Trig et Mach Clk inchangés, enregistrement valide')
    u.call(CHANGE, it, 1)
    u.call(CHANGE, it, -3)
    check(bytes(u.uc.mem_read(REC, 16)) == after and m.saves == [1], 'molette : rien')
    u.call(PRESS, it)
    check(u.uc.mem_read(REC, 16)[14] == 5 + 1 and m.saves == [1, 1] and (show(1)[0] == 'BI'), 'encore : BI, sauvé')
    u.uc.mem_write(REC, bytes(16))
    u.w8 = lambda a, v: u.uc.mem_write(a, bytes([v]))
    u.w8(syms['pol_ready'], 0)
    u.w8(syms['pol_mask'], 0)
    m.track = 5
    u.call(PRESS, it)
    rec = bytes(u.uc.mem_read(REC, 16))
    check(rec[:5] == b'MODS\x01' and rec[14] == 32 + 1 and (rec[5:14] == bytes(9)) and (rec[15] == 90 + sum(rec[4:15]) & 255), 'sans enregistrement : LEVEL/DATA (T6) en crée un valide, masque 0x20, le reste aux défauts')
    shots = []
    for track, rec in ((0, record(None)), (0, record(1))):
        u.uc.mem_write(REC, rec)
        u.w8(syms['pol_ready'], 0)
        m.track = track
        u.move(view, 3)
        shots.append(u.draw(view))
    texts = []
    u.watch[1074207236] = 'printf'
    u.trace.clear()
    u.uc.mem_write(REC, record(1))
    u.move(view, 3)
    u.draw(view)
    texts = [u.cstr(args[5]) for name, args in u.trace if name == 'printf']
    check(not u.bad and 'UNI' in texts and (shots[0] != shots[1]), f"dessin du menu sur la ligne Pol : textes {texts}, l'écran change entre BI et UNI")
    if png:
        out = pathlib.Path(png)
        out.mkdir(parents=True, exist_ok=True)
        M.MB.png(out / 'lfo-polarity-menu.png', shots, scale=4)
        print(f"        images : {out / 'lfo-polarity-menu.png'}")
    del shot_uni

def midi(img, img_without, rt, syms, sc):
    print('5. MIDI : NRPN 1:56 sur le canal FX')
    res = []
    for which, im in (('P', img), ('S', img_without)):
        u = M.UI(im)
        for dest, data in rt:
            SR.ensure_map(u.uc, dest & ~4095, len(data) + (dest & 4095) + 1048575 & ~1048575)
            u.uc.mem_write(dest, data)
        saves = []
        u.hooks[SAVE] = lambda a, saves=saves: saves.append(1)
        res.append((u, saves))
    (u, saves), (us, saves_s) = res
    obj = u.alloc(64)
    u.uc.mem_write(REC, record(None))
    s_sc = sc['S']
    good = True
    for v in (0, 1, 21, 63, 42):
        r = u.call(NRPN_FX, obj, 184, v << 7 | 51)
        rec = bytes(u.uc.mem_read(REC, 16))
        good &= r == 0 and rec[14] == v + 1 and (u.uc.mem_read(syms['pol_mask'], 1)[0] == v) and (not saves) and (rec[15] == 90 + sum(rec[4:15]) & 255) and (u.uc.mem_read(s_sc + 51, 1)[0] == 1)
    check(good, '1:56 = 0, 1, 0x15, 63, 0x2a : le masque, rend 0, enregistrement valide, rien de sauvé, sidechain « changé par MIDI »')
    before = bytes(u.uc.mem_read(REC, 16))
    u.call(NRPN_FX, obj, 184, 64 << 7)
    u.call(NRPN_FX, obj, 184, 127 << 7)
    check(bytes(u.uc.mem_read(REC, 16)) == before and u.uc.mem_read(syms['pol_mask'], 1)[0] == 42, '1:56 = 64, 127 : ignoré')
    blk = struct.unpack('>H', u.uc.mem_read(s_sc + 54, 2))[0]
    u.uc.mem_write(s_sc + 52, struct.pack('>H', blk + 751 & 65535))
    u.hooks[1074276352] = lambda a: 0
    u.call(sc['sc_tick'])
    check(saves == [1] and u.uc.mem_read(s_sc + 51, 1)[0] == 0, 'sc_tick 0,5 s après : sauvé une fois')
    got = []
    u.hooks[sc['sc_nrpn']] = lambda a: got.append(tuple(a[:3])) or 92
    bad = []
    smp = any((d.find(b'SMPN') >= 0 for _, d in rt))
    nums = [n for n in list(range(0, 16384, 97)) + list(range(160, 200)) if n != 184 and (not (smp and 187 <= n <= 201))]
    for n in nums:
        got.clear()
        u.uc.mem_write(REC, record(None))
        r = u.call(NRPN_FX, obj, n, 4660)
        if r != 92 or got != [(obj, n, 4660)] or bytes(u.uc.mem_read(REC, 16)) != record(None):
            bad.append(n)
    check(not bad and (not u.bad), f'tout autre numéro ({len(nums)} essais) : sc_nrpn du sidechain avec les mêmes arguments et la même pile, sa réponse rendue, enregistrement intact {bad[:4]}')
    del us, saves_s

def cost(base_img, img, rt, syms):
    res = {}
    for name, im, m in (('origine', base_img, None), ('modifié, BI', img, 0), ('modifié, UNI partout', img, 63), ('modifié, sans enregistrement', img, None)):
        r = Rig(im, rt)
        if im is img and m is not None:
            r.w8(syms['pol_ready'], 1)
            r.w8(syms['pol_mask'], m)
        sched = masks_schedule(3, 100)
        tg = tracks(random_lfos(random.Random(3), range(7)), None, {k: 16384 for k in range(9, 23)})
        n = [r.counted(lambda: r.block(tg, 14400, sched[b], smooth=False))[1] - 3 for b in range(100)]
        res[name] = (sum(n) / len(n), max(n))
    o = res['origine'][0]
    for name, (avg, mx) in res.items():
        print(f"       {name:30} {avg:7.0f} / {mx:5}   + {avg - o:5.0f}  ({(avg - o) * 1.54 / 1666.67:4.2f} % d'un bloc)")
    worst = max((a for a, _ in res.values())) - o
    check(worst < 150, f"coût : au plus + {worst:.0f} instructions par bloc ({worst * 1.54 / 1666.67:.2f} % d'un bloc)")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks du firmware')
    ap.add_argument('--syntakt', help='Syntakt_OS1.42.syx, pour les moteurs du Syntakt')
    ap.add_argument('--png')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in TWEAKS.glob('[0-9]*.json')}
    load = lambda i: json.loads(files[i].read_text(encoding='utf-8'))
    tweak = json.loads(G.OUT.read_text(encoding='utf-8'))
    every = [load(i) for i in files if i != tweak['id']]
    need = ['mod-settings', 'sidechain']
    others = [load(i) for i in need] + [load(i) for i in args.others.split(',') if i and i not in need + [tweak['id']]]
    with contextlib.redirect_stdout(io.StringIO()):
        build.check_conflicts(others + [tweak])
        pl, _ = build.build_payload(others, stock, args.syntakt)
    base = build.apply_writes(stock, sorted(others, key=lambda t: t['order']))[0] + pl
    img = build.apply_writes(stock, sorted(others + [tweak], key=lambda t: t['order']))[0] + pl
    st_img = None
    if any(('syntakt' in t.get('append', {}) for t in others)):
        import os_dsp
        st_img = os_dsp.dsp_image(args.syntakt)
    rt = [(int(t['append']['dest'], 16), build.payload_runtime(t, stock, st_img)) for t in sorted((t for t in others if t.get('append')), key=lambda t: t['order'])]
    syms = {k: int(v, 16) for k, v in tweak['symbols'].items()}
    sc = {k: int(v, 16) for k, v in load('sidechain')['symbols'].items()}
    print(f"firmware : {', '.join((t['id'] for t in sorted(others + [tweak], key=lambda t: t['order'])))}")
    for n, name, fn in ((0, 'écritures', lambda: writes(stock, base, img, tweak, every, rt)), (1, "BI partout = l'origine", lambda: identity(base, img, rt)), (2, 'pistes en UNI', lambda: unipolar(base, img, rt, syms)), (3, 'lecture du réglage', lambda: loading(img, rt, syms)), (4, None, lambda: menu(img, rt, syms, args.png)), (5, None, lambda: midi(img, base, rt, syms, sc)), (6, 'coût', lambda: cost(base, img, rt, syms))):
        if name:
            print(f'{n}. {name}')
        fn()
    FAIL.extend(M.FAIL)
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S) : {FAIL[:3]}')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
