import pathlib
import re
import shutil
import subprocess
import tempfile
HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / 'machines' / 'gov'
CROSS = next((c for c in ('m68k-linux-gnu-', 'm68k-elf-') if shutil.which(c + 'as')), 'm68k-linux-gnu-')
TIMER = 4228317196
TRACK_BASE = 2147489880
SRAM_BANKS = ((0, 2147490908, 22616), (22616, 2147535552, 8224))
X_VARS = 208640
X_CODE = 207872
XV = dict(X_LAST_T0=0, X_PREV_LOAD=4, X_BLK=8, X_VT0=12, X_FAST=16, X_SLOW=20, X_CUT=24)
FAR = 2147483632
PIECES = ('gov_cut.S', 'gov_key.S', 'gov_gains.S')
ALIGN = {'gov_gains.S': 4}
RECENT = 32
NOTE = 'Régulateur de charge en assembleur (tools/gov_asm.py, notes/36) : pics isolés ignorés, voix la moins audible dans le mix.'

def _pct(x):
    return x * 256 // 100

def assemble(name, at, equ):
    head = ''.join((f'        .equ    {k}, {v:#x}\n' for k, v in sorted(equ.items())))
    with tempfile.TemporaryDirectory() as d:
        src, obj, out = (pathlib.Path(d) / n for n in ('a.S', 'a.o', 'a.bin'))
        src.write_text(head + (SRC / name).read_text(encoding='utf-8'), encoding='utf-8')
        subprocess.run([CROSS + 'as', '-mcpu=54418', '-o', str(obj), str(src)], check=True)
        rel = subprocess.run([CROSS + 'objdump', '-r', str(obj)], capture_output=True, text=True, check=True).stdout
        subprocess.run([CROSS + 'objcopy', '-O', 'binary', '-j', '.text', str(obj), str(out)], check=True)
        return (out.read_bytes(), {})
_BR = re.compile('^(b(?:ra|sr|hi|ls|cc|cs|ne|eq|vc|vs|pl|mi|ge|lt|gt|le))[swl]?$')

def extent(code, run):
    with tempfile.TemporaryDirectory() as d:
        b = pathlib.Path(d) / 'f.bin'
        b.write_bytes(code)
        txt = subprocess.run([CROSS + 'objdump', '-D', '-b', 'binary', '-m', 'm68k:isa-c:emac', f'--adjust-vma={run:#x}', str(b)], capture_output=True, text=True, check=True).stdout
    ins = {}
    for line in txt.splitlines():
        m = re.match('^\\s*([0-9a-f]+):\\t((?:[0-9a-f]{4} )+)\\s*\\t(\\S+)\\s*(.*)$', line)
        if m:
            ins[int(m.group(1), 16)] = (len(m.group(2).split()) * 2, m.group(3), m.group(4))
    seen, todo, end = (set(), [run], run)
    while todo:
        a = todo.pop()
        while a not in seen:
            seen.add(a)
            n, mn, ops = ins[a]
            end = max(end, a + n)
            if mn in ('rts', 'rte') or mn.startswith('jmp'):
                break
            br = _BR.match(mn)
            if br and br.group(1) != 'bsr':
                tgt = int(re.search('0x([0-9a-f]+)', ops).group(1), 16)
                todo.append(tgt)
                if br.group(1) == 'bra':
                    break
            a += n
    return end

def _parts(tweak):
    return [[int(p_['dest'], 16), bytearray.fromhex(p_['hex']), p_] for p_ in tweak['append']['parts'] if 'hex' in p_]

def add_to(tweak, tg_syms=None):
    import payload as gs
    gov = {k: int(v, 16) for k, v in tweak['gov'].items()}
    tg = 'model-tg-st' in tweak.get('requires', [])
    pay = int(tweak['append']['dest'], 16)
    parts = _parts(tweak)

    def where(run):
        a = run
        for off, base, n in SRAM_BANKS:
            pass
        for p_ in parts:
            if p_[0] <= a < p_[0] + len(p_[1]):
                return (p_, a - p_[0])
        raise SystemExit(f'!! régulateur : {run:#x} hors des morceaux de la charge utile')
    G = gs.GOV
    gb = min((v for k, v in gov.items() if k.startswith('gov_')))
    equ = {'O_' + k[4:].upper(): v - gb for k, v in gov.items() if k.startswith('gov_')}
    if max((equ.get('O_' + k, 0) for k in ('FADING', 'STOLEN', 'QUIET', 'AGE', 'FLEN', 'FREE', 'ST'))) > 127:
        raise SystemExit('!! régulateur : tableaux de la passerelle trop éloignés (adressage d8(An,Xi))')
    if any((pay + X_CODE <= v < pay + X_VARS + 256 for v in gov.values())):
        raise SystemExit('!! régulateur : les variables de la passerelle débordent sur la place prévue')
    equ.update({'O_' + k: pay + X_VARS + v - gb for k, v in XV.items()})
    equ.update(GB=gb, TIMER=TIMER, TRACK_BASE=TRACK_BASE, RECENT=RECENT, PRESSURE=_pct(72), STEAL=_pct(G['steal']), TARGET=_pct(G['target']), PEAK=_pct(G['peak']), PEAK_TO=_pct(G['peak'] - G['margin']), SEVERE=_pct(G['severe']), SLOW_SH=G['slow'], IDLE_THR=gs.IDLE_THR, IDLE_BLOCKS=gs.IDLE_BLOCKS, GOV_CUT=FAR, GOV_KEY=FAR, GOV_GAINS=FAR)
    fixed = [('audio_end', 'audio_end.S')] + ([('voice_gate', 'voice_gate_tg.S'), ('voice_after', 'voice_after_tg.S')] if tg else [])
    free = []
    sizes = {src: len(assemble(src, FAR, equ)[0]) for src in [s_ for _, s_ in fixed] + list(PIECES)}
    for name, src in fixed:
        p_, o = where(gov[name])
        n = extent(bytes(p_[1][o:]), gov[name]) - gov[name]
        size = sizes[src]
        a = gov[name] + size
        free.append([a, p_, o + a - gov[name], gov[name] + n - a])
    if not tg:
        lo, hi = (pay + X_CODE, pay + X_VARS)
        for x in tweak['append']['parts']:
            a = int(x['dest'], 16)
            n = len(x['hex']) // 2 if 'hex' in x else x['size'] if 'size' in x else (lambda r: int(r[1], 16) - int(r[0], 16))(x.get('syntakt') or x['cycles'])
        free.append([lo, None, 0, hi - lo])
    where_ = {}
    for src in sorted(PIECES, key=lambda s_: -sizes[s_]):
        size, al = (sizes[src], ALIGN.get(src, 2))
        spot = next((f for f in free if f[3] - -f[0] % al >= size), None)
        pad = -spot[0] % al
        where_[src] = (spot[0] + pad, spot[1], spot[2] + pad)
        spot[0] += pad + size
        spot[2] += pad + size
        spot[3] -= pad + size
    equ.update(GOV_CUT=where_['gov_cut.S'][0], GOV_KEY=where_['gov_key.S'][0], GOV_GAINS=where_['gov_gains.S'][0])
    new_part = bytearray()
    for name, src in fixed:
        p_, o = where(gov[name])
        code = assemble(src, gov[name], equ)[0]
        if len(code) != sizes[src]:
            raise SystemExit(f'!! régulateur : {src} change de taille une fois placé')
        p_[1][o:o + len(code)] = code
    for src, (a, p_, o) in where_.items():
        code = assemble(src, a, equ)[0]
        if len(code) != sizes[src]:
            raise SystemExit(f'!! régulateur : {src} change de taille une fois placé')
        if p_ is None:
            k = a - (pay + X_CODE)
            new_part[len(new_part):k] = bytes(max(0, k - len(new_part)))
            new_part[k:k + len(code)] = code
        else:
            p_[1][o:o + len(code)] = code
    for p_ in parts:
        p_[2]['hex'] = p_[1].hex()
    if new_part:
        tweak['append']['parts'].append({'dest': f'{pay + X_CODE:#x}', 'hex': new_part.hex()})
    tweak['description'] = tweak['description'] + [NOTE]
    return tweak
