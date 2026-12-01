import contextlib
import json
import pathlib
import re
import shutil
import struct
import subprocess
import tempfile
HERE = pathlib.Path(__file__).resolve().parent
SC_TAB = 1125060608
SC_END = 1125122048
SC_TAB0, SC_END0 = (SC_TAB, SC_END)
CHORD_AT = 1126170624
CHORD_BANKS = ((2147490908, 2147513524), (2147535552, 2147543776))
SC_MAX = 14336
CLOCK = 2147489868
OS_CACR = 2769084672
SC_CACR = OS_CACR & ~16777472
MAGIC = 1396917041
STUB = 32
ELF_TAGS = ('md', 'hi', 'macro', 'acid')
HOT_JSON = HERE / 'machines' / 'empty' / 'sram_hot.json'
LAST_ELFS = None

@contextlib.contextmanager
def keep_elfs(gx):
    global LAST_ELFS
    d = LAST_ELFS = pathlib.Path(tempfile.mkdtemp(prefix='sc-elf-'))
    run = gx.run

    def wrapped(cmd, **kw):
        if cmd and cmd[0].endswith('ld'):
            cmd = [cmd[0], '-q'] + list(cmd[1:])
            r = run(cmd, **kw)
            o = pathlib.Path(cmd[cmd.index('-o') + 1])
            shutil.copy(o, d / o.name)
            return r
        return run(cmd, **kw)
    gx.run = wrapped
    try:
        yield d
    finally:
        gx.run = run

def _out(cross, *a):
    return subprocess.run([cross + a[0], *a[1:]], check=True, capture_output=True, text=True).stdout

class Elf:

    def __init__(self, path, cross):
        self.path, self.cross = (str(path), cross)
        self.funcs = {}
        cur = None
        for line in _out(cross, 'readelf', '-sW', self.path).splitlines():
            f = line.split()
            if len(f) < 8 or not f[0].rstrip(':').isdigit():
                continue
            if f[3] == 'FILE':
                cur = f[7]
            elif f[3] == 'FUNC' and int(f[2]) > 0:
                key = f'{cur}:{f[7]}' if f[4] == 'LOCAL' else f[7]
                self.funcs[key] = (int(f[1], 16), int(f[2]))
        secs = {}
        for line in _out(cross, 'readelf', '-SW', self.path).splitlines():
            m = re.match('\\s*\\[\\s*\\d+\\]\\s+(\\S+)\\s+(\\S+)\\s+([0-9a-f]+)\\s+([0-9a-f]+)\\s+([0-9a-f]+)', line)
            if m:
                secs[m.group(1)] = (m.group(2), int(m.group(3), 16), int(m.group(4), 16), int(m.group(5), 16))
        _, self.va, off, size = secs['.text']
        self.text = pathlib.Path(self.path).read_bytes()[off:off + size]
        self.rel = []
        types = set()
        sec = None
        for line in _out(cross, 'readelf', '-rW', self.path).splitlines():
            m = re.match("Relocation section '(\\S+)'", line)
            if m:
                sec = m.group(1)
                continue
            f = line.split()
            if len(f) >= 3 and re.fullmatch('[0-9a-f]{8}', f[0]) and f[2].startswith('R_68K'):
                types.add(f[2])
                if sec == '.rela.text':
                    self.rel.append(int(f[0], 16))

    def u32(self, va):
        return struct.unpack_from('>I', self.text, va - self.va)[0]

    def disasm(self, lo, hi):
        ins = []
        for line in _out(self.cross, 'objdump', '-d', '--no-show-raw-insn', f'--start-address={lo:#x}', f'--stop-address={hi:#x}', self.path).splitlines():
            m = re.match('\\s*([0-9a-f]+):\\s+(\\S+)\\s*(.*)', line)
            if m:
                ins.append((int(m.group(1), 16), m.group(2), m.group(3)))
        return ins
BRANCH = re.compile('b(ra|sr|cc|cs|eq|ne|ge|gt|le|lt|hi|ls|mi|pl|vc|vs)[swl]?$')
REG_NAMES = {**{f'a{k}': k for k in range(8)}, 'fp': 6, 'sp': 7}

def _regs(text):
    out = set()
    for m in re.finditer('%(a[0-7]|fp|sp)(?:-%(a[0-7]|fp|sp))?', text):
        lo = REG_NAMES[m.group(1)]
        hi = REG_NAMES[m.group(2)] if m.group(2) else lo
        out.update(range(lo, hi + 1))
    return out

def _split(op):
    parts, depth, cur = ([], 0, '')
    for ch in op:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            parts.append(cur)
            cur = ''
        else:
            cur += ch
    return parts + [cur] if cur else parts

def _call_only(ins, idx, reg):
    reg = int(reg)
    at = {a: k for k, (a, _, _) in enumerate(ins)}
    seen, todo = (set(), [idx + 1])
    while todo:
        k = todo.pop()
        if k in seen or k >= len(ins):
            continue
        seen.add(k)
        a, mn, op = ins[k]
        ops = _split(re.sub('\\s*<[^>]*>', '', op).strip())
        if mn in ('jsr', 'jmp') and op.strip() == f'%a{reg}@':
            if mn == 'jsr':
                todo.append(k + 1)
            continue
        dst = ops[-1].strip() if ops else ''
        src = ops[:-1] if len(ops) > 1 else [] if mn.startswith(('lea', 'movea', 'move', 'moveq', 'clr')) else ops
        if mn.startswith('movem'):
            if reg in _regs(dst) and '@' not in dst:
                continue
        elif any((reg in _regs(x) for x in src)) or ('@' in dst and reg in _regs(dst)):
            return False
        elif dst in (f'%a{reg}', '%fp' if reg == 6 else None) and mn.startswith(('lea', 'movea', 'move', 'moveq')):
            continue
        elif reg in _regs(dst):
            return False
        if mn in ('jmp',) or mn.startswith('jm'):
            return False
        if BRANCH.match(mn):
            t = re.match('([0-9a-f]+)', op.strip())
            if not t or int(t.group(1), 16) not in at:
                return False
            todo.append(at[int(t.group(1), 16)])
            if mn.startswith('bra'):
                continue
        todo.append(k + 1)
    return True

def image(funcs, cap=SC_MAX):
    chunks, off, skipped = ([], 0, [])
    for elf, k in funcs:
        if k not in elf.funcs:
            skipped.append((k, 'absente'))
            continue
        va, n = elf.funcs[k]
        o = off + 3 & ~3
        if va % 4 == 2:
            o += 2
        if o + n > cap:
            skipped.append((k, 'pas la place'))
            continue
        chunks.append((elf, va, o, n))
        off = o + n
    size = off + 3 & ~3

    def target(v):
        for _, va, o, n in chunks:
            if va <= v < va + n:
                return o + v - va
        return None
    rels = []
    for elf, va, o, n in chunks:
        ins = elf.disasm(va, va + n)
        for r in elf.rel:
            if not va <= r < va + n:
                continue
            t = target(elf.u32(r))
            if t is None:
                continue
            idx = max((i for i, (a, _, _) in enumerate(ins) if a < r))
            a, mn, op = ins[idx]
            ok = mn in ('jsr', 'jmp') and r == a + 2
            if mn == 'lea' and r == a + 2:
                m = re.search(',%a([0-7])$', re.sub('\\s*<[^>]*>', '', op).strip())
                ok = bool(m) and _call_only(ins, idx, m.group(1))
            if ok:
                rels.append((o + r - va, t))
    return ([(va, o, n) for _, va, o, n in chunks], sorted(rels), size, skipped)

def stub(clock_to, ptr, ddr):
    b = b''
    if clock_to:
        b += bytes.fromhex('2039') + struct.pack('>I', CLOCK) + bytes.fromhex('23c0') + struct.pack('>I', clock_to)
    b += bytes.fromhex('2039') + struct.pack('>I', ptr) + bytes.fromhex('6704 2040 4ed0 4ef9') + struct.pack('>I', ddr)
    return b + bytes.fromhex('4e71') * ((STUB - len(b)) // 2)

def layout(n):
    hdr = SC_TAB
    stubs = hdr + 64
    upd = stubs + 2 * STUB * n
    rnd, last, at = (upd + 4 * n, upd + 8 * n, upd + 12 * n)
    mach = at + 4 * n
    return dict(hdr=hdr, stubs=stubs, upd=upd, rnd=rnd, last=last, at=at, mach=mach, data=mach + 28 * n)

def stub_of(i, kind):
    return SC_TAB + 64 + (2 * i + kind) * STUB

def build(machines, elfs, cross, hot=None):
    hot = hot if hot is not None else json.loads(HOT_JSON.read_text(encoding='utf-8'))
    loaded = {t: Elf(elfs / f'{t}.elf', cross) for t in ELF_TAGS}
    n = len(machines)
    L = layout(n)
    data = bytearray()
    mtab = bytearray()
    report = {}
    stubs = bytearray()
    for i, m in enumerate(machines):
        stubs += stub(0, L['upd'] + 4 * i, m['update']) + stub(L['last'] + 4 * i, L['rnd'] + 4 * i, m['render'])
        keys = hot.get(m['name'], [])
        if not keys:
            mtab += struct.pack('>7I', 0, 0, 0, 0, 0, ~0 & 4294967295, ~0 & 4294967295)
            report[m['name']] = dict(size=0)
            continue
        chunks, rels, size, skipped = image([(loaded[k.split('/', 1)[0]], k.split('/', 1)[1]) for k in keys])

        def entry(va):
            for s, o, ln in chunks:
                if s == va:
                    return o
            return 4294967295
        c_at = L['data'] + len(data)
        for s, o, ln in chunks:
            data += struct.pack('>3I', s, o, ln)
        r_at = L['data'] + len(data)
        for o, t in rels:
            data += struct.pack('>2I', o, t)
        mtab += struct.pack('>7I', size, len(chunks), c_at, len(rels), r_at, entry(m['update']), entry(m['render']))
        report[m['name']] = dict(size=size, funcs=len(chunks), rels=len(rels), skipped=skipped, in_update=entry(m['update']) != 4294967295, in_render=entry(m['render']) != 4294967295)
    hdr = struct.pack('>11I', MAGIC, n, L['mach'], L['upd'], L['rnd'], L['last'], L['at'], CHORD_BANKS[0][0], CHORD_BANKS[0][1], CHORD_BANKS[1][0], CHORD_BANKS[1][1]) + struct.pack('>I', SC_CACR)
    out = hdr + bytes(64 - len(hdr)) + bytes(stubs) + bytes(16 * n) + bytes(mtab) + bytes(data)
    if len(stubs) != 2 * STUB * n or SC_TAB + len(out) > SC_END:
        raise SystemExit(f'!! table du cache de code : {len(out)} o')
    return (out, report)
