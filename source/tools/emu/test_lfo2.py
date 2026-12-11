import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import json
import random
import re
import struct
import sys
import test_lfo_plus as L
from test_lfo_plus import Rig, lfo, masks_schedule, s16, s32, A, D, OBJ, LFO_ST, RNG, STACK, EVT, VIEWOBJ
import test_track_filter as TF
from unicorn import UC_HOOK_CODE
from unicorn import m68k_const as mk
sys.path.insert(0, str(L.HERE.parent))
import build
import gen_lfo2 as G
import os_file as T
TWEAKS = L.TWEAKS
TWEAK = TWEAKS / '69-lfo2.json'
LFO_FN = 1074338482
FAIL = L.FAIL
check = L.check
ROOT = L.HERE.parent.parent
HOST = {30: 2, 32: 4, 33: 5, 35: 7}

def own_list(release=False):
    s = (ROOT / ('build-release.sh' if release else 'build-own.sh')).read_text(encoding='utf-8')
    ids = re.search('MODS="\\$ID,([^"]+)"', s).group(1).split(',')
    own = sorted(TWEAKS.glob('24-rel-*.json' if release else '24-own-*.json'))[-1]
    return [json.loads(own.read_text(encoding='utf-8'))['id']] + [i for i in ids if i not in ('lfo2', 'lfo2-te')]

def enc(l2):
    m = l2['mult'] ^ 4
    return {2: (l2['spd'] ^ 112) & 127, 7: (l2['dep'] ^ 64) & 127, 5: l2['wave'] & 15 | (m & 15) << 4, 4: l2['dest'] & 63 | (m & 16) << 2}

def tracks(l1, l2=None, base=None, lows=None):
    b = bytearray(L.tracks(l1, None, base))
    for t in range(6):
        p = 14 + 66 * t
        lo = dict((lows or {}).get(t, {}))
        if l2:
            lo.update(enc(l2[t]))
        for k, v in lo.items():
            b[p + 2 * k + 1] = v
    return bytes(b)

def words(r, t, ks):
    return [s16(r.r16(OBJ + 14 + 66 * t + 2 * k)) for k in ks]

def identity(base_img, img, rt, syms):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    rnd = random.Random(11)
    base = {k: 16384 for k in range(9, 23)}
    ks = list(range(1, 33))
    same, n = (True, 600)
    for blk in range(n):
        if blk % 100 == 0:
            l1 = [lfo(spd=rnd.randrange(32513), mult=rnd.randrange(24), fade=rnd.choice((16384, 12288, 22528)), dest=rnd.choice((0, 10, 11, 12, 13, 14, 20, 21, 28, 29)), wave=rnd.randrange(15), sph=rnd.randrange(32513), mode=rnd.randrange(5), dep=rnd.randrange(32513)) for _ in range(6)]
            lows = {t: {2: rnd.randrange(256), 5: rnd.randrange(256), 7: rnd.randrange(256), 4: rnd.choice((0, 64, 128, 192))} for t in range(6)}
            tg = tracks(l1, None, base, lows)
            tempo = rnd.choice((14400, 9000))
        mask = rnd.randrange(64) if rnd.random() < 0.05 else 0
        oks = S.block(tg, tempo, mask)
        okp = P.block(tg, tempo, mask)
        same &= oks and okp and all((words(S, t, ks) == words(P, t, ks) for t in range(6))) and (S.rd(LFO_ST, 192) == P.rd(LFO_ST, 192)) and (S.rd(RNG, 8) == P.rd(RNG, 8))
    check(same, f"{n} blocs, LFO 2 éteint, octets bas de MULT/WAVE/MODE au hasard : mots k 1..32, état des LFO, générateur = l'origine ; registres et pile rendus")
    check(P.r8(syms['ready']) == 0, "LFO 2 éteint : son état n'est pas touché (ready reste à 0)")
    check(not (S.bad or P.bad or S.asserts or P.asserts), 'aucun accès hors mémoire, aucune assertion')

class Model:

    def __init__(self, S):
        self.S, self.st2 = (S, bytes(192))

    def block(self, tg, tempo, mask, l2):
        S = self.S
        S.uc.mem_write(L.TGT, tg)
        S.call(L.SMOOTH, L.TGT)
        st1 = S.rd(LFO_ST, 192)
        fake = bytearray(S.rd(OBJ, 14 + 7 * 66))
        for t in range(6):
            p = 14 + 66 * t
            M = l2[t]
            for k, v in ((1, M['spd'] << 8), (2, M['mult'] << 8), (4, M['dest'] << 8), (5, M['wave'] << 8), (8, M['dep'] << 8)):
                struct.pack_into('>H', fake, p + 2 * k, v)
        F = 2634022912
        S.uc.mem_write(F, bytes(fake))
        S.uc.mem_write(LFO_ST, self.st2)
        S.w32(L.TEMPO, tempo)
        S.call(LFO_FN, F, tempo, mask)
        self.st2 = S.rd(LFO_ST, 192)
        S.uc.mem_write(LFO_ST, st1)
        for t in range(6):
            dst = struct.unpack_from('>i', self.st2, 32 * t + 16)[0]
            q = struct.unpack_from('>i', self.st2, 32 * t + 20)[0]
            if dst == 0 or not 0 <= dst <= 32:
                continue
            a = OBJ + 14 + 66 * t + 2 * dst
            S.w16(a, min(max(s16(S.r16(a)) + q, 0), 32512))
        S.call(LFO_FN, OBJ, tempo, mask)

def audio(base_img, img, rt, syms):
    S, P = (Rig(base_img, rt), Rig(img, rt))
    base = {k: 16384 for k in range(9, 23)}
    ks = list(range(1, 33))
    for seed in (2, 3, 4):
        rnd = random.Random(seed)
        S.reset_lfo()
        P.reset_lfo(syms)
        model = Model(S)
        l1 = [lfo(spd=rnd.randrange(17408, 32513), mult=rnd.randrange(24), fade=rnd.choice((16384, 12288, 22528)), dest=rnd.choice((14, 11, 0)), wave=rnd.choice((0, 1, 2, 3, 4, 5, 7, 10, 14)), sph=rnd.randrange(32513), mode=(t + seed) % 5, dep=rnd.randrange(32513)) for t in range(6)]
        l2 = [dict(spd=rnd.randrange(68, 128), mult=(3 * t + seed) % 24, wave=(0, 1, 2, 3, 4, 5, 7, 8, 9, 11, 13, 14)[(2 * t + seed) % 12], dest=(11, 12, 14, 28, 20, 0)[(t + seed) % 6], dep=rnd.choice((rnd.randrange(128), 127, 0))) for t in range(6)]
        tg = tracks(l1, l2, base)
        sched = masks_schedule(seed, 400)
        same, moving = (True, set())
        for blk in range(400):
            model.block(tg, 14400, sched[blk], l2)
            ok = P.block(tg, 14400, sched[blk])
            a = [words(S, t, ks) for t in range(6)]
            b = [words(P, t, ks) for t in range(6)]
            same &= ok and a == b and (S.rd(LFO_ST, 192) == P.rd(LFO_ST, 192))
            moving.add(tuple((b[t][l2[t]['dest'] - 1] for t in range(6) if l2[t]['dest'])))
        st_ok = P.rd(G.SCR + 192, 192) == model.st2
        check(same and st_ok and (len(moving) > 50), f"tirage {seed} : 400 blocs, LFO 2 sur {[M['dest'] for M in l2]} (LFO 1 sur {[x['dest'] for x in l1]}), formes {[M['wave'] for M in l2]}, mult {[M['mult'] for M in l2]} : mots, états des deux LFO = le modèle ; {len(moving)} sorties différentes")
    check(not (S.bad or P.bad or S.asserts or P.asserts), 'aucun accès hors mémoire, aucune assertion')

def obj(u, ws):
    TF.att_obj(u, ws.get(0, 0), [(k, v) for k, v in ws.items() if k])

def k_(u, k):
    return TF.att_k(u, k)

def getset(img, rt, syms):
    u = TF.UI(img, rt[0] if rt else None)
    tf = G.tf_syms()
    get, put, page = (syms['lfo2_get'], syms['lfo2_set'], syms['page'])
    check(u.u32(1074778448) == get and u.u32(1074778512) == put, 'vtable 0x400fd134 : [28] -> lfo2_get, [92] -> lfo2_set')
    l2 = dict(spd=85, mult=21, wave=11, dest=28, dep=19)
    lo = enc(l2)
    ws = {1: 24832, 2: 1280 | lo[2], 3: 16384, 4: 3584 | lo[4], 5: 768 | lo[5], 6: 8704, 7: 512 | lo[7], 8: 23040, 0: 1315, 10: 13398}
    u.uc.mem_write(page, b'\x00')
    res = []
    for id_, want in ((29, 24832), (30, 1280), (32, 3584), (33, 768), (35, 512), (36, 23040), (31, 16384), (34, 8704), (8, None), (6, None), (42, None), (28, None)):
        obj(u, ws)
        if want is None:
            want = u.call(tf['att_get'], TF.OBJ, id_)
            obj(u, ws)
        res.append(u.call(get, TF.OBJ, id_) == want and u.sp_ok and (not u.bad))
    check(all(res), f'page LFO 1 : get = LFO 1 (octet haut des mots hôtes), Attack, FX Type, PITCH comme avant {res}')
    res = []
    for id_, v in ((30, 2304), (32, 2816), (33, 1536), (35, 1024), (29, 4608), (8, 17664), (6, 768), (42, 8704)):
        k = HOST.get(id_)
        if k:
            obj(u, ws)
            u.call(put, TF.OBJ, id_, v, 0, 0)
            ok = k_(u, k) == v | ws[k] & 255 and all((k_(u, kk) == vv for kk, vv in ws.items() if kk != k))
        else:
            obj(u, ws)
            u.call(tf['att_set'], TF.OBJ, id_, v, 0, 0)
            want = bytes(u.uc.mem_read(TF.SNDP, 96))
            obj(u, ws)
            u.call(put, TF.OBJ, id_, v, 0, 0)
            ok = bytes(u.uc.mem_read(TF.SNDP, 96)) == want
        res.append(ok and u.sp_ok and (not u.bad))
    check(all(res), f"page LFO 1 : set d'un mot hôte ne change que son octet haut (LFO 2 gardé) ; SPD, Attack comme avant {res}")
    u.uc.mem_write(page, b'\x01')
    res = []
    for id_, want in ((29, 85 << 8), (30, 21 << 8), (33, 11 << 8), (32, 28 << 8), (36, 19 << 8), (31, 16384), (34, 8704), (35, 512), (42, None)):
        obj(u, ws)
        if want is None:
            want = u.call(tf['att_get'], TF.OBJ, id_)
            obj(u, ws)
        res.append(u.call(get, TF.OBJ, id_) == want and u.sp_ok and (not u.bad))
    check(all(res), f"page LFO 2 : get de SPD, MULT, WAVE, DEST, DEP = LFO 2 ; FADE, SPH, MODE (communs), PITCH : LFO 1 / l'OS {res}")
    res = []
    rnd = random.Random(5)
    for _ in range(60):
        field = rnd.choice(('spd', 'mult', 'wave', 'dest', 'dep'))
        idm = {'spd': 29, 'mult': 30, 'wave': 33, 'dest': 32, 'dep': 36}[field]
        top = {'spd': 127, 'mult': 23, 'wave': 14, 'dest': 32, 'dep': 127}[field]
        val = rnd.randrange(top + 1)
        flag = rnd.choice((0, 1))
        obj(u, ws)
        u.hooks[1073804472] = ('plock', 0)
        u.hooks[1074591846] = ('app', 0)
        u.calls.clear()
        u.call(put, TF.OBJ, idm, val << 8, 119, flag)
        want = dict(l2, **{field: val})
        lo2 = enc(want)
        exp = dict(ws)
        for k in (2, 4, 5, 7):
            exp[k] = ws[k] & 65280 | lo2[k]
        got = {k: k_(u, k) for k in ws}
        locks = [tuple(c[1][2:4]) for c in u.calls if c[0] == 'plock']
        changed = [(i, exp[k]) for i, k in sorted(HOST.items()) if exp[k] != ws[k]]
        res.append(got == exp and (sorted(locks) == changed if flag else not locks) and u.sp_ok and (not u.bad) or (field, val, flag, {k: hex(v) for k, v in got.items()}, locks))
    bad = [r for r in res if r is not True]
    check(not bad, f'page LFO 2 : set des 5 champs (60 au hasard) : seuls leurs bits changent, dans le ou les mots hôtes (MULT : WAVE et DEST) ; trig tenu : p-lock du mot hôte entier sous son id {bad[:3]}')
    res = []
    for id_, d, field, want in ((29, 5, 'spd', 90), (36, -32, 'dep', 0), (30, 3, 'mult', 23), (33, 2, 'wave', 6)):
        obj(u, ws)
        u.hooks.update({1074591846: ('app', 0), 1073789250: ('cc_out', 0)})
        u.call(1073788886, TF.OBJ, id_, d << 8, 0, 0, 0, 0, 0)
        lo2 = enc(dict(l2, **{field: want}))
        res.append(all((k_(u, k) == ws[k] & 65280 | lo2[k] for k in (2, 4, 5, 7))) and u.sp_ok and (not u.bad) or (id_, {k: hex(k_(u, k)) for k in (2, 4, 5, 7)}))
    check(all((r is True for r in res)), f'page LFO 2, potard (0x4000b7d6) : SPD +5, DEP -32 (borné à 0), MULT +3 (borné à 23 par le descripteur de LFO 1), WAVE +2 {res}')
    res = []
    for id_, field, start, deltas, want in ((36, 'dep', 19, [32], 20), (36, 'dep', 19, [1], 20), (36, 'dep', 19, [128], 20), (36, 'dep', 19, [384], 21), (36, 'dep', 19, [32] * 10, 29), (36, 'dep', 19, [-32], 18), (36, 'dep', 19, [-32] * 4, 15), (36, 'dep', 19, [32] * 3 + [-32] * 3, 19), (36, 'dep', 126, [32] * 3, 127), (36, 'dep', 0, [-32], 0), (36, 'dep', 64, [64], 65), (29, 'spd', 85, [32], 86), (29, 'spd', 85, [32] * 5, 90), (29, 'spd', 85, [-32], 84), (29, 'spd', 127, [32], 127)):
        l2f = dict(l2, **{field: start})
        lof = enc(l2f)
        wsf = {**ws, **{k: ws[k] & 65280 | lof[k] for k in (2, 4, 5, 7)}}
        obj(u, wsf)
        u.hooks.update({1074591846: ('app', 0), 1073789250: ('cc_out', 0)})
        for d in deltas:
            u.call(1073788886, TF.OBJ, id_, d, 0, 0, 0, 0, 0)
        lo2 = enc(dict(l2, **{field: want}))
        res.append(all((k_(u, k) == ws[k] & 65280 | lo2[k] for k in (2, 4, 5, 7))) and u.sp_ok and (not u.bad) or (field, start, deltas[:2], len(deltas), {k: hex(k_(u, k)) for k in (2, 4, 5, 7)}))
    check(all((r is True for r in res)), f"page LFO 2, potard à petits pas (0x4000b7d6, delta < 0x100) : SPD2 et DEP2 montent d'une unité par cran, descendent comme avant, bornés 0..127 {res}")
    u.uc.mem_write(page, b'\x00')
    obj(u, ws)
    u.call(1073788886, TF.OBJ, 36, 32, 0, 0, 0, 0, 0)
    check(k_(u, 8) == ws[8] + 32 and all((k_(u, k) == ws[k] for k in (2, 4, 5, 7))) and u.sp_ok and (not u.bad), f"page LFO 1, potard à petits pas : DEP de LFO 1 +0x20 (fin, comme l'OS), LFO 2 inchangé {hex(k_(u, 8))}")
    u.uc.mem_write(page, b'\x01')
    check(u.u32(1074778492) == syms['lfo2_cc'], 'vtable 0x400fd134 [72] (CC sortant) -> lfo2_cc')
    u.hooks.clear()
    u.call(syms['lfo2_boot'])
    obj(u, ws)
    check(u.sp_ok and (not u.bad), 'démarrage : lfo2_boot, tf_boot, construction des tables des paramètres')
    ccs = [u.call(1074112504, i) for i in range(9, 14)]
    check(ccs == [111, 112, 113, 114, 115] and [u.call(1074112504, i) for i in (29, 36, 8)] == [102, 109, 29], f'CC des descripteurs 9..13 = 111..115 ; LFO 1 et Attack inchangés {ccs}')
    res = []
    for pg in (0, 1):
        u.uc.mem_write(page, bytes([pg]))
        for id_, field, top in ((9, 'spd', 127), (10, 'mult', 23), (11, 'wave', 14), (12, 'dest', 32), (13, 'dep', 127)):
            obj(u, ws)
            got = u.call(get, TF.OBJ, id_)
            obj(u, ws)
            u.hooks.update({1073804472: ('plock', 0), 1074591846: ('app', 0)})
            u.call(put, TF.OBJ, id_, 32512, 0, 0)
            lo2 = enc(dict(l2, **{field: top}))
            res.append(got == l2[field] << 8 and all((k_(u, k) == ws[k] & 65280 | lo2[k] for k in (2, 4, 5, 7))) and u.sp_ok and (not u.bad) or (pg, id_, hex(got)))
    check(all((r is True for r in res)), f'ids 9..13, page LFO 1 ou 2 : get = LFO 2, set (127) borné : SPD 127, MULT 23, WAVE 14, DEST 32, DEP 127, octets hauts gardés {res}')
    u.uc.mem_write(page, b'\x00')
    res = []
    for cc, field, v in ((111, 'spd', 34), (112, 'mult', 7), (113, 'wave', 9), (114, 'dest', 13), (115, 'dep', 112), (114, 'dest', 100), (112, 'mult', 90)):
        obj(u, ws)
        u.hooks.update({1073784398: ('machine', 0), 1074591846: ('app', 0), 1073804472: ('plock', 0)})
        u.call(1073788264, TF.OBJ, cc, v, 0)
        want = {'dest': min(v, 32), 'mult': min(v, 23)}.get(field, v)
        lo2 = enc(dict(l2, **{field: want}))
        res.append(all((k_(u, k) == ws[k] & 65280 | lo2[k] for k in (2, 4, 5, 7))) and u.sp_ok and (not u.bad) or (cc, v, {k: hex(k_(u, k)) for k in (2, 4, 5, 7)}))
    check(all((r is True for r in res)), f'CC 111..115 reçus : SPD2, MULT2, WAVE2, DEST2, DEP2 (bornés), LFO 1 gardé {res}')
    res = []
    for pg, id_, want in ((1, 29, 9), (1, 30, 10), (1, 33, 11), (1, 32, 12), (1, 36, 13), (1, 31, 31), (0, 29, 29), (0, 32, 32), (1, 8, 8)):
        u.uc.mem_write(page, bytes([pg]))
        u.hooks.clear()
        obj(u, ws)
        u.hooks.update({1074591846: ('app', 0), 1073789250: ('cc_out', 0), 1073804472: ('plock', 0), 1073791142: ('valid', 1)})
        u.calls.clear()
        u.call(1073787508, TF.OBJ, id_, 768, 0, 0, 1)
        outs = [c[1][1] for c in u.calls if c[0] == 'cc_out']
        res.append(outs == [want] and u.sp_ok and (not u.bad) or (pg, hex(id_), outs))
    check(all((r is True for r in res)), f'CC sortant (vt[72]) : page LFO 2 -> descripteurs 9..13 (SPD, MULT, WAVE, DEST, DEP), FADE et page LFO 1 -> LFO 1, Attack -> Attack {res}')
    u.uc.mem_write(page, b'\x00')
    return u

def sound(base_img, img, rt):
    pl = rt[0] if rt else None
    a, b = (TF.UI(base_img, pl), TF.UI(img, pl))
    rnd = random.Random(7)
    ok_all, n = (True, 0)
    for fn in (1074114464, 1074114644):
        for lfo_dest in (14, 28, 10, 0):
            l2 = dict(spd=rnd.randrange(128), mult=rnd.randrange(24), wave=rnd.randrange(15), dest=rnd.choice((11, 28, 31, 14)), dep=rnd.randrange(128))
            lo = enc(l2)
            s = bytearray(TF.sound_bytes(__import__('numpy').random.default_rng(n), lfo=lfo_dest))
            s[38], s[39] = (7, 0)
            s[0:20] = bytes(20)
            for k, o in lo.items():
                s[20 + 2 * k + 1] = o
            n += 1
            ra, reca, la, back_a = TF.save_load(a, bytes(s), fn)
            rb, recb, lb, back_b = TF.save_load(b, bytes(s), fn)
            diff = [i for i in range(100) if reca[i] != recb[i]]
            ok = ra == rb and diff in ([], [37]) and (recb[37] == lo[4])
            if fn == 1074114464:
                ok &= all((TF.kw(back_b, k) & 255 == lo[k] for k in (2, 4, 5, 7)))
                ok &= all((TF.kw(back_b, k) >> 8 == TF.kw(back_a, k) >> 8 for k in (2, 4, 5, 7)))
                ok &= [TF.kw(back_b, k) for k in range(33) if k not in (2, 4, 5, 7)] == [TF.kw(back_a, k) for k in range(33) if k not in (2, 4, 5, 7)]
            ok_all &= ok and (not b.bad)
            if not ok:
                print('   ', hex(fn), lfo_dest, diff, [hex(TF.kw(back_b, k)) for k in (2, 4, 5, 7)], lo)
    check(ok_all, f"{n} sons sauvés (formats 2 et 1) puis rechargés : enregistrement = l'origine sauf l'octet +37 (octet bas de DEST) ; LFO 2 revient entier, LFO 1 (y compris vers Filter Cutoff, k 28) et tous les autres mots = l'origine")
    s = bytearray(TF.sound_bytes(__import__('numpy').random.default_rng(99), lfo=14))
    s[38], s[39] = (7, 0)
    for k in (2, 4, 5, 7):
        s[20 + 2 * k + 1] = 0
    _, rec, _, back = TF.save_load(b, bytes(s))
    check(all((TF.kw(back, k) & 255 == 0 for k in (2, 4, 5, 7))) and rec[37] == 0, "son d'avant (rien en +37) : octets bas à zéro, LFO 2 aux défauts du LFO d'origine, aucune destination")

def plocks(img, rt):
    u = TF.UI(img, rt[0] if rt else None)
    RAM, FILE = (TF.RAM, TF.FILE)
    u.uc.mem_write(RAM, (b'\xff\xff' * (34 * 64) + b'\x00' * 33) * 6)
    locks = [(0, 1, 2, 1109), (0, 2, 4, 2667), (1, 3, 5, 759), (2, 4, 7, 307), (3, 5, 4, 7231), (5, 63, 7, 1151)]
    for t, st, k, v in locks:
        u.uc.mem_write(RAM + t * 4385 + st * 68 + 2 * k, struct.pack('>H', v))
        u.uc.mem_write(RAM + t * 4385 + 4352 + k, b'\x01')
    u.uc.mem_write(FILE, b'\x00' * 10400)
    u.call(1074116956, FILE, RAM, 0)
    u.uc.mem_write(RAM, (b'\xff\xff' * (34 * 64) + b'\x00' * 33) * 6)
    u.call(1074116454, RAM, FILE)
    got = [struct.unpack('>H', u.uc.mem_read(RAM + t * 4385 + st * 68 + 2 * k, 2))[0] for t, st, k, _ in locks]
    check(got == [v for *_, v in locks] and (not u.bad), "p-locks de MULT, DEST, WAVE, MODE (avec LFO 2 dans l'octet bas) : sauvés puis relus entiers, au même pas")

def page(img, rt, syms):
    P = Rig(img, rt)
    pg, eat, view = (syms['page'], syms['eat'], VIEWOBJ + 56)
    P.w32(syms['view'], view)
    P.stub(L.ORIG_KEY, P.logged('orig', 119))
    P.stub(L.NEEDS_REDRAW, P.logged('redraw'))
    seq = [(8, 0, 119, 0, 0, True, False), (8, 1, 1, 1, 1, False, True), (8, 9, 119, 1, 1, True, False), (8, 0, 1, 1, 0, False, False), (8, 3, 119, 1, 0, True, False), (9, 1, 119, 1, 0, True, False), (8, 1, 119, 1, 0, True, False), (8, 0, 119, 1, 0, True, False)]
    good = True
    for code, flags, ret, p_, e_, orig, redraw in seq:
        P.uc.mem_write(EVT, struct.pack('>5I', 0, 0, 0, code, flags))
        P.log.clear()
        r = P.call(P.r32(L.P_KEY), view, EVT, check='touche')
        names = [x[0] for x in P.log]
        good &= r == ret and P.r8(pg) == p_ and (P.r8(eat) == e_) and (('orig' in names) == orig) and ((('redraw', view) in [x[:2] for x in P.log]) == redraw)
    check(good, "touche [LFO] : appui sur LFO 1 -> LFO 2 (redessin), relâchement avalé ; répétition, FUNC, autre touche, appui sur LFO 2 -> l'original (qui ferme la page au relâchement)")
    P.stub(L.VIEW_CTOR, P.logged('ctor', 85))
    P.w8(pg, 1)
    P.w8(eat, 1)
    P.log.clear()
    r = P.call(syms['lfo2_ctor'], VIEWOBJ, check='création')
    check(r == 85 and P.log == [('ctor', VIEWOBJ, 0, 0, 0, 0, 0)] and (P.r32(syms['view']) == view) and (P.r8(pg) == 0) and (P.r8(eat) == 0), "création : constructeur d'origine, vue = objet + 56, page LFO 1")
    P.stub(L.VIEW_CTOR, None)
    for other, cleared in ((VIEWOBJ + 1024, False), (VIEWOBJ, True)):
        P.w32(syms['view'], view)
        P.w8(pg, 1)
        sp = STACK - 64
        P.uc.mem_write(sp, struct.pack('>3I', 168430090, 185273099, other))
        P.uc.reg_write(A[7], sp)
        P.uc.reg_write(A[2], other)
        P.uc.emu_start(1074632696, 1074632702, count=1000)
        st = (P.r32(syms['view']), P.r8(pg))
        check(st == ((0, 0) if cleared else (view, 1)) and P.uc.reg_read(A[2]) == 168430090, f"destruction {('de la vue LFO : page LFO 1, plus de vue' if cleared else 'd un autre objet : rien')}")

def cost(base_img, img, rt, syms):
    base = {k: 16384 for k in range(9, 23)}
    l1 = [lfo(dest=14, wave=t % 6, mult=6) for t in range(6)]
    out = {}
    for name, im, l2 in (('origine', base_img, None), ('LFO 2 éteint', img, None), ('LFO 2 sur 6 pistes', img, [dict(spd=96, mult=6, wave=t % 6, dest=11, dep=100) for t in range(6)])):
        r = Rig(im, rt)
        tg = tracks(l1, l2, base)
        for _ in range(5):
            r.block(tg, 14400, 0)
        r.uc.mem_write(L.TGT, tg)
        r.call(L.SMOOTH, L.TGT)

        def one():
            r.w32(L.ARG, L.TGT)
            r.w32(L.ARG + 4, 0)
            r.uc.reg_write(A[2], OBJ)
            r.uc.reg_write(A[3], L.ARG)
            r.uc.reg_write(A[7], STACK - 64)
            r.uc.emu_start(L.SITE, L.SITE_END, count=10000000)
        _, out[name] = r.counted(one)
    blk = 108225
    o = out['origine']
    check(out['LFO 2 éteint'] - o < 40 and out['LFO 2 sur 6 pistes'] - o < 2000, f"instructions par bloc (appel des LFO) : origine {o}, LFO 2 éteint {out['LFO 2 éteint']} (+{out['LFO 2 éteint'] - o}), LFO 2 sur 6 pistes {out['LFO 2 sur 6 pistes']} (+{out['LFO 2 sur 6 pistes'] - o}, {100 * (out['LFO 2 sur 6 pistes'] - o) / blk:.2f} % d'un bloc)")
PAT, PTRK = (2438987776, 2438988032)

class Locks:

    def __init__(self, u):
        self.u, self.d, self.own_at_rec = (u, {}, [])
        uc = u.uc
        uc.mem_write(PTRK, bytes(64))
        uc.mem_write(PTRK + 44, struct.pack('>I', PAT))
        uc.mem_write(PTRK + 56, struct.pack('>I', 0))
        for a, n in ((1074591846, 'app'), (1073802128, 'proj'), (1073816594, 'trk'), (1073803784, 'seq')):
            u.hooks[a] = (n, 0)
        u.hooks[1073795020] = ('ptrk', PTRK)
        u.hooks[1073832962] = ('nsteps', 63)
        u.hooks[1074266848] = ('new', 0)
        u.hooks[1074266860] = ('delete', 0)
        self.fn = {1073797674: self.read, 1073798862: self.write, 1073798380: self.clear, 1073791588: self.step}
        uc.hook_add(UC_HOOK_CODE, self._hook)

    def _hook(self, uc, addr, size, ud):
        f = self.fn.get(addr)
        if f is None:
            return
        sp = uc.reg_read(mk.UC_M68K_REG_A7)
        args = struct.unpack('>5I', uc.mem_read(sp + 4, 20))
        r = f(*args)
        if r is None:
            return
        uc.reg_write(mk.UC_M68K_REG_D0, r & 4294967295)
        uc.reg_write(mk.UC_M68K_REG_PC, struct.unpack('>I', uc.mem_read(sp, 4))[0])
        uc.reg_write(mk.UC_M68K_REG_A7, sp + 4)

    def step(self, this, id_, v, delta, _):
        if id_ != 32:
            return None
        return max(0, min(32512, s32(v) + s32(delta)))

    def read(self, pat, trk, step, k, _):
        return s16(self.d.get((step, k), 65535))

    def write(self, pat, trk, step, k, v):
        self.d[step, k] = v & 65535
        return 1

    def clear(self, pat, trk, step, k, _):
        self.d.pop((step, k), None)
        return 1

def locks(img, rt, syms):
    u = TF.UI(img, rt[0] if rt else None)
    L = Locks(u)
    pg, own = (syms['page'], syms['own'])
    LGET, LSET, LCLR, LSTEP = (1074778456, 1074778460, 1074778464, 1073784312)
    check([u.u32(a) for a in (LGET, LSET, LCLR)] == [syms[n] for n in ('lfo2_lget', 'lfo2_lset', 'lfo2_lclr')], "vtable 0x400fd134 [36] [40] [44] (verrous d'un pas) -> lfo2_lget, lfo2_lset, lfo2_lclr")
    l2 = dict(spd=48, mult=6, wave=3, dest=12, dep=80)
    lo = enc(l2)
    ws = {1: 24832, 2: 1280 | lo[2], 3: 16384, 4: 3584 | lo[4], 5: 768 | lo[5], 6: 8704, 7: 512 | lo[7], 8: 23040, 0: 1315}
    res = []

    def t(label, ok, *info):
        res.append((label, bool(ok) and u.sp_ok and (not u.bad), *info))

    def fresh():
        obj(u, ws)
        L.d.clear()

    def page(n):
        u.uc.mem_write(pg, bytes([n]))

    def lget(id_, st=3):
        return s32(u.call(u.u32(LGET), TF.OBJ, id_, st))

    def knob(id_, delta, st=3):
        if lget(id_, st) < 0:
            v = u.call(u.u32(1074778448), TF.OBJ, id_)
            u.call(u.u32(LSET), TF.OBJ, id_, v, st)
        return u.call(LSTEP, TF.OBJ, id_, delta, st)

    def hx(d):
        return {k: hex(v) for k, v in sorted(d.items())}
    fresh()
    page(1)
    knob(29, 5 << 8)
    sp5 = enc(dict(l2, spd=53))[2]
    t('A page 2 SPD +5', L.d == {(3, 2): 32768 | sp5} and lget(29) == 53 << 8, hx(L.d))
    page(0)
    t('A page 1 : MULT et SPD de LFO 1 sans verrou', lget(30) == -1 and lget(29) == -1, lget(30), lget(29))
    knob(30, 2 << 8)
    t('B page 1 MULT +2', L.d == {(3, 2): 1792 | sp5} and lget(30) == 1792, hx(L.d))
    page(1)
    t('B page 2 : SPD2 gardé', lget(29) == 53 << 8, lget(29))
    knob(30, 3 << 8)
    knob(33, 2 << 8)
    knob(32, 1 << 8)
    knob(36, -(16 << 8))
    w = enc(dict(l2, spd=53, mult=9, wave=5, dest=13, dep=64))
    t('C page 2 MULT2 WAVE2 DEST2 DEP2', L.d == {(3, 2): 1792 | w[2], (3, 4): 32768 | w[4], (3, 5): 32768 | w[5], (3, 7): 32768 | w[7]}, hx(L.d))
    t('C page 2 : lecture', [lget(i) for i in (29, 30, 33, 32, 36)] == [x << 8 for x in (53, 9, 5, 13, 64)], [lget(i) for i in (29, 30, 33, 32, 36)])
    page(0)
    t('C page 1 : MULT verrouillé, WAVE DEST MODE non', [lget(i) for i in (30, 33, 32, 35)] == [1792, -1, -1, -1], [lget(i) for i in (30, 33, 32, 35)])
    knob(32, 1 << 8, 7)
    k4 = L.d.get((7, 4), 0)
    page(1)
    t('D page 1 DEST, autre pas', k4 == 3968 and lget(32, 7) == -1, hex(k4))
    u.call(u.u32(LCLR), TF.OBJ, 29, 3)
    t('E page 2 : SPD2 effacé, MULT de LFO 1 gardé', L.d.get((3, 2)) == 1920 and lget(29) == -1, hx(L.d))
    page(0)
    u.call(u.u32(LCLR), TF.OBJ, 30, 3)
    t('E page 1 : MULT effacé -> plus de verrou k2', (3, 2) not in L.d and lget(30) == -1, hx(L.d))
    page(1)
    u.call(u.u32(LCLR), TF.OBJ, 30, 3)
    t('E page 2 : MULT2 effacé (WAVE et DEST, octets bas)', set(L.d) == {(3, 7), (7, 4)} and lget(36) == 64 << 8, hx(L.d))
    fresh()
    knob(31, 1 << 8)
    t("F page 2 : FADE comme l'original", L.d == {(3, 3): 16640}, hx(L.d))
    for pg_, id_, want_own in ((1, 29, 127), (1, 33, 15), (1, 36, 127), (0, 30, 65280), (0, 32, 65280)):
        fresh()
        page(pg_)
        seen = []
        h = u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: seen.append(struct.unpack('>H', uc.mem_read(own, 2))[0]), begin=1073804472, end=1073804472)
        u.hooks[1073804472] = ('rec', 0)
        u.call(syms['lfo2_set'], TF.OBJ, id_, 2816, 0, 1)
        u.uc.hook_del(h)
        del u.hooks[1073804472]
        t(f'G enregistrement page {pg_ + 1} id {id_:#x}', seen == [want_own] and struct.unpack('>H', u.uc.mem_read(own, 2))[0] == 0, seen)
    for pre, own_v, val, k, want in ((None, 127, 1298, 2, 32786), (1844, 127, 1298, 2, 1810), (32853, 65280, 2322, 2, 2389), (None, 65280, 2322, 2, 2432), (None, 15, 838, 5, 32838), (2035, 15, 838, 5, 2038), (None, 127, 1298, 1, 1298), (None, 0, 1298, 2, 1298)):
        fresh()
        if pre is not None:
            L.d[5, k] = pre
        u.uc.mem_write(own, struct.pack('>H', own_v))
        u.call(1073833066, PTRK, 5, k, val)
        u.uc.mem_write(own, b'\x00\x00')
        got = L.d.get((5, k))
        t(f'G écriture k{k} own {own_v:#x} sur {pre and hex(pre)}', got == want, hex(got or 0), hex(want))
    bad = [r for r in res if not r[1]]
    for r in bad:
        print('   ', r)
    check(not bad, f'trig tenu : chaque LFO verrouille sa moitié du mot partagé (potard vt[48], lecture, effacement), enregistrement en direct ; {len(res)} cas')

def halves(stock):
    import mcengine as E
    import seqrig as S
    deps = ['track-filter-te' if TWEAK.name.endswith('-te.json') else 'track-filter-soft']
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in TWEAKS.glob('[0-9]*.json')}
    tws = [json.loads(files[i].read_text(encoding='utf-8')) for i in deps]
    tweak = json.loads(TWEAK.read_text(encoding='utf-8'))
    pl, _ = build.build_payload(tws, stock, None)
    base = bytes(build.apply_writes(stock, sorted(tws, key=lambda t: t['order']))[0]) + pl
    img = bytes(build.apply_writes(stock, sorted(tws + [tweak], key=lambda t: t['order']))[0]) + pl
    cases = [(2, 1298, [32853 - 65536, 1920, 1844, None], [1365, 1810, 1844, 1298]), (5, 1350, [1023, 33015 - 65536, None, 2578], [838, 1527, 1350, 2578]), (4, 3596, [32785 - 65536, 640, None, 771], [3601, 524, 3596, 771]), (7, 560, [32848 - 65536, 2432, None, 320], [592, 2352, 560, 320])]

    def play(im, k, snd_w, lks):
        r = S.Rig(E.Engine(im), 120)
        t = 0
        r.uc.mem_write(S.Rig.sound(t) + 20 + 2 * k, struct.pack('>H', snd_w))
        r.param(t, k, snd_w)
        for st, v in enumerate(lks):
            r.set_step(t, st, vel=100, length=14, note=60)
            if v is not None:
                r.set_lock(t, st, k, v)
        tgt = S.TARGETS + 14 + 66 * t + 2 * k
        for st in range(len(lks)):
            r.schedule_step(t, st, r.now + r.blk + 4 * st * r.blk)
        seen = []
        for _ in range(4 * len(lks) + 2):
            r.block()
            w = r.r16(tgt, False)
            if not seen or seen[-1] != w:
                seen.append(w)
        return [w for w in seen]
    res = []
    for k, snd_w, lks, want in cases:
        got = play(img, k, snd_w, lks)
        org = play(base, k, snd_w, lks)
        res.append((k, got == want or got[-len(want):] == want, [hex(x) for x in got], [hex(x) for x in org]))
    for k, ok, got, org in res:
        print(f'    k{k} : LFO 2 {got}, origine {org}')
    check(all((r[1] for r in res)), "lecture : chaque demi-verrou ne remplace que sa moitié du mot (k2, k4, k5, k7), l'autre garde la valeur du son ; un trig sans verrou rend le son")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='tweaks du firmware (défaut : build-own.sh)')
    ap.add_argument('--only', default='', help='sections (ex. 1,3)')
    ap.add_argument('--release', action='store_true', help='la version publique : 69-lfo2-te.json par-dessus track-filter-te, mods de build-release.sh (notes/128)')
    args = ap.parse_args()
    global TWEAK
    if args.release:
        TWEAK = TWEAK.with_name('69-lfo2-te.json')
        G.TF_SOFT = G.TF_SOFT.with_name('48-track-filter-te.json')
    stock = T.main_os_from_syx(args.cycles)
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in TWEAKS.glob('[0-9]*.json')}
    tweak = json.loads(TWEAK.read_text(encoding='utf-8'))
    ids = [i for i in args.others.split(',') if i] or own_list(args.release)
    others = [json.loads(files[i].read_text(encoding='utf-8')) for i in ids]
    build.check_conflicts(others + [tweak])
    pl, _ = build.build_payload(others, stock, None)
    base = bytes(build.apply_writes(stock, sorted(others, key=lambda t: t['order']))[0]) + pl
    img = bytes(build.apply_writes(stock, sorted(others + [tweak], key=lambda t: t['order']))[0]) + pl
    rt = L.payload_runtimes(others, stock, None)
    syms = {k: int(v, 16) for k, v in tweak['symbols'].items()}
    only = {int(x) for x in args.only.split(',') if x} or set(range(1, 10))
    print(f"firmware : {', '.join((t['id'] for t in sorted(others + [tweak], key=lambda t: t['order'])))}")
    steps = ((1, "LFO 2 éteint = l'origine", lambda: identity(base, img, rt, syms)), (2, 'LFO 2', lambda: audio(base, img, rt, syms)), (3, 'get / set', lambda: getset(img, rt, syms)), (4, 'son', lambda: sound(base, img, rt)), (5, 'p-locks', lambda: plocks(img, rt)), (6, 'page LFO', lambda: page(img, rt, syms)), (7, 'coût', lambda: cost(base, img, rt, syms)), (8, 'verrous du trig tenu', lambda: locks(img, rt, syms)), (9, 'lecture des demi-verrous', lambda: halves(stock)))
    for n, name, fn in steps:
        if n in only:
            print(f'{n}. {name}', flush=True)
            fn()
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
