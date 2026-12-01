import struct
BASE = 1073742848

def decode(img, va):
    o = va - BASE
    w = struct.unpack_from('>H', img, o)[0]
    raw = lambda n: '\t.short\t' + ', '.join((f'{x:#06x}' for x in struct.unpack_from(f'>{n // 2}H', img, o))) + '\n'
    if w & 61951 == 8239:
        return (4, raw(4), None)
    if w & 61944 == 45184:
        return (2, raw(2), None)
    if w & 65528 == 21184:
        return (2, raw(2), None)
    if w & 61944 == 16872:
        return (4, raw(4), None)
    if w == 18647:
        return (4, raw(4), None)
    if w & 65280 == 25856 and w & 255 not in (0, 255):
        d = w & 255
        return (2, None, va + 2 + (d - 256 if d & 128 else d))
    raise SystemExit(f'!! {va:#x} : instruction {w:#06x} non prévue après une borne')

def detour(img, va, bound, label):
    b0, b1 = (img[va - BASE], img[va - BASE + 1])
    reg = b0 >> 1 & 7
    lines = [f'\t.globl\t{label}\n{label}:\n', f'\tmove.l\t#{bound - 76 + b1}, %d{reg}\n']
    at, tail = (va + 2, [])
    while at < va + 6:
        n, text, target = decode(img, at)
        if target is None:
            lines.append(text)
        else:
            lines.append(f'\tbcs.w\t{label}_t\n')
            tail = [f'{label}_t:\n', f'\tjmp\t{target:#x}\n']
        at += n
    w = struct.unpack_from('>H', img, at - BASE)[0]
    if bound > 255 and w & 61951 == 4156 and (w >> 9 & 7 == reg):
        lines.append(f'\tmoveq\t#0, %d{reg}\n')
    lines.append(f'\tjmp\t{at:#x}\n')
    return (''.join(lines + tail), at - va)

def asm(img, sites, bound):
    return ''.join((detour(img, va, bound, f'bound_{va:x}')[0] for va in sites))
