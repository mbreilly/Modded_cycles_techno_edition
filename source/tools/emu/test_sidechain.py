import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import contextlib
import io
import json
import pathlib
import struct
import sys
import numpy as np
from unicorn import UC_HOOK_CODE
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import gen_sidechain as G
import mcengine as E
import seqrig as S
import sprites
import test_mod_settings as M
import os_file as T
DEV = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13'
BASE = build.BASE
REC = 1078893440
UNIT = 65536
BLOCK = 108000
FAIL = []
ATK_MS, HOLD_MS = ((0, 1, 2, 5, 10, 20, 50), (0, 10, 20, 40, 80, 160))
REL_MS = (10, 20, 30, 50, 75, 100, 150, 200, 250, 300, 400, 500, 600, 800)

def check(ok, msg):
    print(('  ok    ' if ok else '  ÉCHEC ') + msg, flush=True)
    if not ok:
        FAIL.append(msg)
    return ok

def record(usb=0, src=None, duck=None, depth=None, atk=None, hold=None, rel=None, damaged=False):
    rec = bytearray(b'MODS' + bytes([1, usb]) + bytes(10))
    for k, v in enumerate((src, duck, depth, atk, hold, rel), 1):
        rec[5 + k] = 0 if v is None else v + 1
    rec[15] = 90 + sum(rec[4:15]) & 255
    if damaged:
        rec[15] ^= 1
    return bytes(rec)

def blocks(ms):
    return ms * 3 // 2

def step(ms):
    return UNIT // blocks(ms) if blocks(ms) else UNIT

def settings(rec):
    ok = rec[:4] == b'MODS' and rec[15] == 90 + sum(rec[4:15]) & 255
    val = lambda k, n, d: rec[5 + k] - 1 if ok and 0 < rec[5 + k] <= n else d
    return dict(src=val(1, 7, 0), duck=val(2, 64, 63), depth_q=val(3, 21, 16) * 1024 // 5, atk=step(ATK_MS[val(4, 7, 1)]), hold=blocks(HOLD_MS[val(5, 6, 2)]), rel=step(REL_MS[val(6, 14, 6)]))

def gain(x, g):
    return (x >> 16) * g + ((x & 4294967295 & 65535) * g >> 16)

def ramp(x, a0, a1):
    st = a0 - a1 >> 5
    g = UNIT - a0
    y = np.empty(32, dtype=np.int64)
    for i in range(31):
        g += st
        y[i] = gain(int(x[i]), g)
    y[31] = gain(int(x[31]), UNIT - a1)
    return y

class Model:

    def __init__(self, cfg):
        self.c, self.env, self.stage, self.cnt, self.att = (cfg, 0, 0, 0, [0] * 6)

    def block(self, trig, x):
        c = self.c
        if c['src'] and trig >> c['src'] - 1 & 1:
            self.stage, self.cnt = (1, c['hold'])
        if self.stage == 1:
            self.env += c['atk']
            if self.env >= UNIT:
                self.env, self.stage = (UNIT, 2)
        elif self.stage == 2:
            if self.cnt:
                self.cnt -= 1
            else:
                self.stage = 3
        elif self.stage == 3:
            if self.env > c['rel']:
                self.env -= c['rel']
            else:
                self.env, self.stage = (0, 0)
        mask = c['duck'] & ~(1 << c['src'] - 1) if c['src'] else 0
        a = self.env * c['depth_q'] & 4294967295
        a >>= 12
        y = x.copy()
        for t in range(6):
            goal = a if mask >> t & 1 else 0
            if goal | self.att[t]:
                y[t] = ramp(x[t], self.att[t], goal)
                self.att[t] = goal
        return y

def code_ranges(tweaks):
    out = []
    for t in tweaks:
        for w in t['writes']:
            if len(w['new']) >= 64:
                out.append((w['off'] + BASE, len(w['new']) // 2))
    return out

def play(img, extra, rec, sc=None, blocks_n=420, bpm=300):
    with contextlib.redirect_stdout(io.StringIO()):
        e = E.Engine(img, extra_code=extra)
    S.ensure_map(e.uc, 4228349952, 4096)
    rig = S.Rig(e, bpm)
    e.uc.mem_write(REC, rec)
    t0 = rig.now + 2 * rig.blk + rig.blk // 3
    for s in range(8):
        if s % 2 == 0:
            rig.set_step(0, s, vel=127, note=36)
            rig.schedule_step(0, s, t0 + s * S.STEP)
        for t in range(1, 6):
            rig.set_step(t, s, vel=100, note=48 + 3 * t + s, length=S.LEN_1_8)
            rig.schedule_step(t, s, t0 + s * S.STEP + 997 * t)
    pre, cost = ([], [0])
    if sc:
        e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: pre.append(np.frombuffer(bytes(uc.mem_read(2147489880, 768)), '>i4').reshape(6, 32).astype(np.int64)), begin=sc['sc_post'], end=sc['sc_post'])
        for lo, n in sc['ranges']:
            e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s_, d: cost.__setitem__(0, cost[0] + 1), begin=lo, end=lo + n - 1)
    outs, trigs, costs = ([], [], [])
    for _ in range(blocks_n):
        cost[0] = 0
        info = rig.block()
        outs.append(info['out'])
        trigs.append(info['trig'])
        costs.append(cost[0])
    return (outs, pre, trigs, costs, e.unmapped)

def sound_tests(ref_img, img, extra, sc):
    print("1. son, sans réglage ou source sur OFF : la sortie de l'OS")
    r_out, _, r_trig, _, r_bad = play(ref_img, extra, bytes(16))
    check(not r_bad and any((np.abs(o).max() for o in r_out)) and (sum((bool(t & 1) for t in r_trig)) == 3), f'référence : {len(r_out)} blocs, trois trigs sur T1 (pas 0, 2, 4), du son sur les six pistes ({[int(max((np.abs(o[t]).max() for o in r_out))) for t in range(6)]})')
    for label, rec in (('aucun enregistrement', bytes(16)), ('enregistrement abîmé', record(src=0, damaged=True)), ('source OFF', record(src=0)), ('source OFF, profondeur 100, toutes les pistes', record(src=0, depth=20, duck=63))):
        out, pre, trig, costs, bad = play(img, extra, rec, sc)
        check(not bad and trig == r_trig and all((np.array_equal(a, b) for a, b in zip(out, r_out))), f'{label} : sortie identique bloc par bloc, mêmes masques de trigs ; au plus {max(costs)} instructions du sidechain par bloc, {int(np.median(costs))} en médiane')
    print('2. son, source T1')
    cases = (('défauts (80 %, 1 ms, 20 ms, 150 ms), toutes les pistes', dict(src=1)), ('100 %, attaque 0, maintien 0, relâchement 30 ms, T2 T4 T6', dict(src=1, depth=20, atk=0, hold=0, rel=2, duck=42)), ('50 %, attaque 10 ms, maintien 40 ms, relâchement 75 ms, T3 T5', dict(src=1, depth=10, atk=4, hold=3, rel=4, duck=20)), ('profondeur 0', dict(src=1, depth=0)), ('source T3, défauts (T3 jamais baissée)', dict(src=3)))
    worst = 0
    for label, kw in cases:
        rec = record(**kw)
        out, pre, trig, costs, bad = play(img, extra, rec, sc)
        cfg = settings(rec)
        m = Model(cfg)
        exp = [m.block(t, x) for t, x in zip(trig, pre)]
        same_model = all((np.array_equal(a, b) for a, b in zip(out, exp)))
        same_in = all((np.array_equal(a, b) for a, b in zip(pre, r_out)))
        src = cfg['src'] - 1
        mask = cfg['duck'] & ~(1 << src)
        untouched = all((np.array_equal(o[t], r[t]) for o, r in zip(out, r_out) for t in range(6) if not mask >> t & 1))
        ducked = [t for t in range(6) if mask >> t & 1 and any((not np.array_equal(o[t], r[t]) for o, r in zip(out, r_out)))]
        env_full = [i for i in range(len(out)) if m.env == UNIT]
        tail = all((np.array_equal(o, r) for o, r in zip(out[-20:], r_out[-20:]))) if m.stage == 0 else None
        extra_ok = True
        note = ''
        if kw.get('depth') == 0:
            extra_ok = all((np.array_equal(o, r) for o, r in zip(out, r_out)))
            note = ' ; rien ne change'
        elif kw.get('depth') == 20:
            m2, full = (Model(cfg), [])
            for i, (t, x) in enumerate(zip(trig, pre)):
                before = m2.att[1]
                m2.block(t, x)
                if before == UNIT and m2.att[1] == UNIT:
                    full.append(i)
            extra_ok = bool(full) and all((not out[i][t].any() for i in full for t in range(6) if mask >> t & 1))
            note = f' ; silence au plein ({len(full)} blocs)'
        worst = max(worst, max(costs))
        check(not bad and same_in and same_model and untouched and extra_ok and (kw.get('depth') == 0 or ducked) and (tail is not False), f"{label} : entrée de sc_post = sortie de l'OS, sortie = modèle (trame par trame, {len(out)} blocs), pistes non choisies et source intactes, baissées {[t + 1 for t in ducked]}{note}{(', retour à 1 à la fin' if tail else '')} ; au plus {max(costs)} instructions par bloc, {int(np.median(costs))} en médiane")
        del env_full
    return worst

def menu_tests(img, sc, ms, png, runtimes=()):
    print('3. menu (le vrai Config Menu)')
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    u = M.UI(img)
    for dest, data in runtimes:
        S.ensure_map(u.uc, dest & ~4095, len(data) + (dest & 4095) + 1048575 & ~1048575)
        u.uc.mem_write(dest, data)
    tgt = u.u32(1073990044)
    check(u.u32(1073990042) >> 16 == 20217 and tgt == sc['sc_cfg_tail'] and (u.u32(tgt - 8) == 1297040467) and (u.u32(tgt - 4) == sc['sc_tick']), '0x4003c99a : jmp sc_cfg_tail, précédé de « MODS » et de sc_tick (qui appelle mods_tick) comme cfg_tail')
    for i in range(2):
        cfg = u.alloc(M.CFG_SIZE)
        u.call(M.CFG_CTOR, cfg)
    labels = [u.label(i) for i in u.items(cfg)]
    page = u.u32(s['page_h']) - 56
    items = u.items(page)
    plabels = [u.label(i) for i in items]
    want = ['USB Out', 'SC Src', 'SC Amt', 'SC Atk', 'SC Hold', 'SC Rel'] + [f'Duck T{t}' for t in range(1, 7)]
    check(not u.bad and labels[-1] == 'Mods' and (plabels == want), f'Config Menu construit deux fois : page {plabels}')
    saves = []
    u.hooks[1074022840] = lambda a: saves.append(1)
    u.uc.mem_write(REC, bytes(16))
    shots = []
    seen = []
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: seen.append(struct.unpack('>9I', uc.mem_read(uc.reg_read(M.mk.UC_M68K_REG_A7) + 4, 36))), begin=1074207760, end=1074207760)

    def show(rows):
        out = []
        for r in range(rows):
            seen.clear()
            u.call(sc['sc_draw'], row(r), items[r + 1], M.CANVAS, 100, 40)
            a = seen[-1]
            fmt = u.cstr(a[7])
            out.append(fmt.replace('%d', str(a[8])))
        return out

    def row(r):
        st, clo = (u.alloc(16), u.alloc(4))
        u.w32(clo, r)
        u.w32(st, clo)
        return st
    v0 = show(11)
    check(v0 == ['OFF', '80', '1', '20', '150'] + ['ON'] * 6, f'sans enregistrement : {v0}')
    u.uc.mem_write(REC, record(usb=1))
    usb_before = bytes(u.uc.mem_read(REC, 16))
    it = items[1]
    u.call(sc['sc_press'], row(0), it)
    editing = u.uc.mem_read(it + 80, 1)[0]
    u.move(page, 1)
    shots.append(u.draw(page))
    redraws, page_h = ([], u.u32(s['page_h']))
    h = u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: redraws.append(u.u32(uc.reg_read(M.mk.UC_M68K_REG_A7) + 4)), begin=1074225282, end=1074225282)
    shown = []
    for d in (1, 1, -1):
        n_r = len(redraws)
        u.call(sc['sc_change'], row(0), it, d)
        shown.append((show(1)[0], redraws[n_r:] == [page_h]))
    u.uc.hook_del(h)
    check(shown == [('T1', True), ('T2', True), ('T1', True)], f'SC Src, molette +1 +1 -1 : la page redemandée à chaque cran (0x40076082, la vue de la page), {shown}')
    n_saves = len(saves)
    u.call(sc['sc_press'], row(0), it)
    v1 = show(11)
    rec = bytes(u.uc.mem_read(REC, 16))
    check(editing == 1 and u.uc.mem_read(it + 80, 1)[0] == 0 and (n_saves == 0) and (len(saves) == 1) and (v1[0] == 'T1') and (v1[5] == 'SRC') and (rec[:6] == usb_before[:6]) and (settings(rec)['src'] == 1), f'SC Src : édition, molette +1 +1 -1, sortie : {v1[0]}, sauvé une fois en sortant, USB Audio inchangé (6CH), enregistrement valide ; T1 affichée {v1[5]}')
    u.call(sc['sc_press'], row(4), items[5])
    for _ in range(20):
        u.call(sc['sc_change'], row(4), items[5], 1)
    hi = show(11)[4]
    for _ in range(30):
        u.call(sc['sc_change'], row(4), items[5], -1)
    lo = show(11)[4]
    u.call(sc['sc_press'], row(4), items[5])
    check(hi == '800' and lo == '10', f'SC Rel bornée : {lo} .. {hi}')
    k = len(saves)
    u.call(sc['sc_press'], row(7), items[8])
    u.call(sc['sc_press'], row(5), items[6])
    v2 = show(11)
    check(v2[5:] == ['SRC', 'ON', 'OFF', 'ON', 'ON', 'ON'] and len(saves) == k + 1 and (settings(bytes(u.uc.mem_read(REC, 16)))['duck'] == 59), f'Duck T3 : OFF, sauvé ; Duck T1 (la source) : rien : {v2[5:]}')
    shots.append(u.draw(page))
    if png:
        out = pathlib.Path(png)
        out.mkdir(parents=True, exist_ok=True)
        M.MB.png(out / 'sidechain.png', shots, scale=4)
        print(f"  images : {out / 'sidechain.png'}")

def midi_tests(ref_img, img, sc, ms, cpu, runtimes=()):
    print('5. MIDI (NRPN 1:50..1:55, canal FX)')
    s = {k: int(v, 16) for k, v in ms['symbols'].items()}
    st = sc['S']
    mk = M.mk

    def rig(image):
        u = M.UI(image)
        for dest, data in runtimes:
            S.ensure_map(u.uc, dest & ~4095, len(data) + (dest & 4095) + 1048575 & ~1048575)
            u.uc.mem_write(dest, data)
        u.call(1074111092)
        obj, model = (u.alloc(16), u.alloc(131072))
        u.call(1073789146, obj, model)
        log = []
        u.hooks[1074022840] = lambda a: log.append('save')
        u.hooks[1073761690] = lambda a: log.append('stop')
        u.hooks[1073761716] = lambda a: log.append('restart')
        u.hooks[1074225282] = lambda a: 0
        u.uc.reg_write(mk.UC_M68K_REG_SR, 8192)
        u.uc.reg_write(mk.UC_M68K_REG_CR_CACR, 2769084672)
        return (u, obj, log)

    def nrpn(u, obj, number, value):
        return u.call(u.u32(u.u32(obj) + 76), obj, number, value, 0, 0) & 255

    def outcome(u, obj, number, value):
        try:
            return nrpn(u, obj, number, value)
        except Exception:
            return ('arrêt', u.uc.reg_read(mk.UC_M68K_REG_PC))
    b, bo, log = rig(img)
    b.uc.mem_write(REC, record(usb=1))
    fn = b.u32(b.u32(bo) + 76)
    rec = lambda: bytes(b.uc.mem_read(REC, 16))
    r = nrpn(b, bo, 178, 1 << 7)
    c = settings(rec())
    check(fn == 1073787970 and r == 0 and (c['src'] == 1) and (b.uc.mem_read(st + 44, 1)[0] == 1) and (not log) and (rec()[5] == 1), f"1:50 = 1 : rend {r}, SC Src = T1 dans l'enregistrement et appliqué ; rien de sauvé dans la réception ; USB Audio inchangé")
    cases = ((179, 63, 'duck', 63), (179, 64, 'duck', 63), (180, 55, 'depth_q', 11 * 1024 // 5), (180, 101, 'depth_q', 11 * 1024 // 5), (180, 100, 'depth_q', 4096), (181, 6, 'atk', step(50)), (181, 7, 'atk', step(50)), (182, 5, 'hold', blocks(160)), (182, 6, 'hold', blocks(160)), (183, 13, 'rel', step(800)), (183, 14, 'rel', step(800)), (183, 0, 'rel', step(10)), (178, 7, 'src', 1), (178, 0, 'src', 0), (179, 42, 'duck', 42))
    bad = []
    for n, v, key, want in cases:
        r = nrpn(b, bo, n, v << 7 | 99)
        got = settings(rec())[key]
        if r or got != want:
            bad.append((n, v, key, got, want))
    check(not bad and (not log) and (rec()[5] == 1), f'1:51..1:55 : valeurs, bornes et hors plage ignorés ({len(cases)} cas) {bad}')
    nrpn(b, bo, 175, 0)
    check(b.uc.mem_read(s['mods_req'], 1)[0] == 1 and (not log), '1:47 passe toujours à Mod Settings (noté pour mods_tick)')
    a, ao, _ = rig(ref_img)
    diff = []
    for number in [x for x in range(0, 16384, 7) if x not in (175, *range(178, 184))] + [x for x in range(160, 200) if x not in (175, *range(178, 184))]:
        for v in (0, 64 << 7, 16383):
            ra, rb = (outcome(a, ao, number, v), outcome(b, bo, number, v))
            if ra != rb:
                diff.append((number, v, ra, rb))
    check(not diff, f'tout autre numéro : la réponse du même firmware sans le sidechain ({len(diff)} différent)')
    if not cpu:
        print("  (pas de moniteur CPU : la sauvegarde par l'horloge n'est pas essayée)")
        return
    cm = {k: int(v, 16) for k, v in cpu['symbols'].items()}
    b, bo, log = rig(img)
    b.uc.mem_write(REC, record())
    nrpn(b, bo, 178, 2 << 7)
    blk = lambda: struct.unpack('>H', b.uc.mem_read(st + 52, 2))[0]
    b.call(cm['cm_led'])
    early = list(log)
    b.uc.mem_write(st + 52, struct.pack('>H', blk() + 751 & 65535))
    b.uc.reg_write(mk.UC_M68K_REG_SR, 9984)
    b.call(cm['cm_led'])
    at7 = list(log)
    b.uc.reg_write(mk.UC_M68K_REG_SR, 8192)
    b.call(cm['cm_led'])
    once = list(log)
    b.call(cm['cm_led'])
    again = list(log)
    b.uc.mem_write(s['mods_req'], b'\x02')
    b.call(cm['cm_led'])
    check(not early and (not at7) and (once == ['save']) and (again == ['save']) and (log[1:] == ['save', 'stop', 'restart']) and (settings(rec())['src'] == 2), f"horloge de l'interface (cm_led -> cm_mods -> sc_tick) : rien avant 0,5 s ni à IPL 7, puis sauvé une fois ; mods_tick toujours appelé (1:47 : {log[1:]})")
    track_tests(rig, img, cm)

def track_tests(rig, img, cm):
    print('5b. piste sélectionnée (CC 119, canal FX)')
    b, _, _ = rig(img)
    sent = []
    b.hooks[1074276016] = lambda a: sent.append((a[0], bytes(b.uc.mem_read(a[1], a[0])), a[2])) or 0
    m = b.call(1073802128, b.call(1074591846))
    tick = lambda: (sent.clear(), b.call(cm['cm_led']), list(sent))[2]
    before = tick()
    d = b.alloc(256)
    b.w32(m + 16, d)
    os_track = lambda: b.call(1073816594, m)
    os_fx = lambda: b.call(1073819266, m, 6)

    def at(track, ch):
        b.w32(d + 4, track)
        b.w32(d + 120, ch)
        assert os_track() == track and os_fx() == ch, (track, ch, os_track(), os_fx())
        return tick()
    cc = lambda ch, t: [(3, bytes((176 | ch, 119, t)), 1)]
    steps = [((2, 0), cc(0, 2)), ((2, 0), []), ((5, 0), cc(0, 5)), ((5, 9), cc(9, 5)), ((5, 16), []), ((0, 16), []), ((0, 3), cc(3, 0)), ((6, 3), []), ((0, 3), []), ((1, 15), cc(15, 1))]
    bad = [(i, got, want) for i, ((t, ch), want) in enumerate(steps) if (got := at(t, ch)) != want]
    check(not before and (not bad), f'sans projet : rien ; puis un CC 119 (B0+canal FX, 119, piste) à chaque changement de piste ou de canal FX, rien sur OFF ni pour une piste > T6 ({len(steps)} pas) {bad}')
    b.uc.reg_write(M.mk.UC_M68K_REG_SR, 9984)
    b.w32(d + 4, 4)
    check(not tick(), "à IPL 7 : rien (l'horloge n'appelle pas sc_tick)")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks du firmware (menu et écritures)')
    ap.add_argument('--syntakt')
    ap.add_argument('--png')
    ap.add_argument('--menu-only', action='store_true', help='sans les essais du son (longs)')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in DEV.glob('[0-9]*.json')}
    load = lambda i: json.loads(files[i].read_text(encoding='utf-8'))
    tw = json.loads(G.OUT.read_text(encoding='utf-8'))
    ms = load('mod-settings')
    sc = {k: int(v, 16) for k, v in tw['symbols'].items()}
    sc['ranges'] = [(w['off'] + BASE, len(w['new']) // 2) for w in tw['writes'] if w['off'] + BASE in sprites.MASKS]
    others = [load(i) for i in args.others.split(',') if i and i not in ('mod-settings', 'sidechain')]
    print('0. écritures')
    ms_img = bytes(build.apply_writes(stock, [ms])[0])
    for w in tw['writes']:
        va = w['off'] + BASE
        cur = ms_img[w['off']:w['off'] + len(w['new']) // 2].hex()
        if cur != w['old']:
            FAIL.append(f'{va:#x}')
    check(not [f for f in FAIL if f.startswith('0x')], f"octets d'origine des {len(tw['writes'])} écritures (par-dessus Mod Settings)")
    for va in sorted(sc and dict(sc['ranges'])):
        size, const, _, kept = sprites.MASKS[va]
        ok = stock[va - BASE:va - BASE + size] == stock[kept - BASE:kept - BASE + size] and stock.count(struct.pack('>I', va)) == 1
        if not ok:
            check(False, f'masque {va:#x}')
    check(len(sc['ranges']) == len(tw['writes']) // 2 - 1, f"{len(sc['ranges'])} masques, chacun identique au masque gardé, désigné une seule fois, redirigé")
    with contextlib.redirect_stdout(io.StringIO()):
        build.check_conflicts(others + [ms, tw])
    full = sorted(others + [ms, tw], key=lambda t: t['order'])
    print(f"firmware (menu) : {', '.join((t['id'] for t in full))}")
    with contextlib.redirect_stdout(io.StringIO()):
        pl, _ = build.build_payload(full, stock, args.syntakt)
    img_full = bytes(build.apply_writes(stock, full)[0]) + pl
    plain = [t for t in others if not t.get('append')]
    ref = sorted(plain + [ms], key=lambda t: t['order'])
    mine = sorted(plain + [ms, tw], key=lambda t: t['order'])
    print(f"firmware (son) : {', '.join((t['id'] for t in mine))}")
    extra = code_ranges(mine)
    worst = 0 if args.menu_only else sound_tests(bytes(build.apply_writes(stock, ref)[0]), bytes(build.apply_writes(stock, mine)[0]), extra, sc)
    st_img = None
    if any(('syntakt' in t.get('append', {}) for t in full)):
        import os_dsp
        st_img = os_dsp.dsp_image(args.syntakt)
    rt = [(int(t['append']['dest'], 16), build.payload_runtime(t, stock, st_img)) for t in full if t.get('append')]
    menu_tests(img_full, sc, ms, args.png, rt)
    cpu = next((t for t in full if t['id'] == 'cpu-monitor'), None)
    without = [t for t in full if t['id'] != 'sidechain']
    midi_tests(bytes(build.apply_writes(stock, without)[0]) + pl, img_full, sc, ms, cpu, rt)
    print('6. coût')
    if not args.menu_only:
        check(worst <= 0.025 * BLOCK, f"au plus {worst} instructions du sidechain par bloc ({100 * worst / BLOCK:.2f} % d'un bloc)")
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
