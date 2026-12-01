import math
N = 34
VTABLE = 1074862024
DESC = 28

def _bars():
    g = [[0] * N for _ in range(N)]
    c = 16.5
    for i in range(8):
        x = 1 + i * 4
        a = 15 * math.exp(-i / 3.2) * (1 if i else 0.75) + 1.5
        if i == 1:
            a = 15.5
        for y in range(N):
            if abs(y - c) <= a:
                for dx in range(3):
                    g[y][x + dx] = 1
    return [''.join(('#' if v else '.' for v in row)) for row in g]

def _bass():
    g = [[0] * N for _ in range(N)]
    for x in range(N):
        top = int(round(30 - 24 * (1 - x % 17 / 16)))
        for y in range(top, 31):
            g[y][x] = 1
    return [''.join(('#' if v else '.' for v in row)) for row in g]

def _drone():
    g = [[0] * N for _ in range(N)]
    for k, yc in enumerate((8, 17, 26)):
        for x in range(N):
            y = yc + 2.2 * math.sin(x / 33 * 2 * math.pi + k * 1.3)
            for yy in range(N):
                if abs(yy - y) <= 1.6:
                    g[yy][x] = 1
    return [''.join(('#' if v else '.' for v in row)) for row in g]

def _noise():
    g = [[0] * N for _ in range(N)]
    v = 12345
    for y in range(N):
        for x in range(N):
            v = v * 1103515245 + 12345 & 2147483647
            dx, dy = (max(6 - x, 0, x - 27), max(6 - y, 0, y - 27))
            if dx * dx + dy * dy <= 36 and (v >> 16) % 100 < 50:
                g[y][x] = 1
    return [''.join(('#' if v else '.' for v in row)) for row in g]

def _empty():
    g = [[0] * N for _ in range(N)]
    for i in range(3, 31):
        if (i - 3) % 6 < 4 or i == 30:
            for a, b in ((i, 3), (i, 30), (3, i), (30, i)):
                g[a][b] = 1
    return [''.join(('#' if v else '.' for v in row)) for row in g]

def _midi():
    g = [[0] * N for _ in range(N)]
    c = 16.5
    for y in range(N):
        for x in range(N):
            r = math.hypot(x - c, y - c)
            if 14.0 <= r <= 16.0 and (not (abs(x - c) <= 2.5 and y < c)):
                g[y][x] = 1
    for x in range(14, 20):
        for y in range(1, 5):
            if x in (14, 19) or y == 4:
                g[y][x] = 1
    for a in (180, 135, 90, 45, 0):
        px, py = (c + 9 * math.cos(math.radians(a)), c + 9 * math.sin(math.radians(a)))
        for y in range(N):
            for x in range(N):
                if math.hypot(x - px, y - py) <= 1.9:
                    g[y][x] = 1
    return [''.join(('#' if v else '.' for v in row)) for row in g]
ICONS = {'bars': _bars(), 'bass': _bass(), 'drone': _drone(), 'noise': _noise(), 'empty': _empty(), 'midi': _midi()}
ORDER = ('bars', 'bass', 'drone', 'noise', 'empty', 'midi')

def rows_bytes(art):
    if len(art) != N or any((len(r) != N for r in art)):
        raise SystemExit('!! image de 34 x 34 attendue')
    out = bytearray()
    for r in (''.join((art[N - 1 - i][c] for i in range(N))) for c in range(N)):
        v = 0
        for i, ch in enumerate(r):
            if ch == '#':
                v |= 1 << 63 - i
        out += v.to_bytes(8, 'big')
    return bytes(out)

def c_source():

    def arr(b):
        return ', '.join((f'0x{x:02x}' for x in b))
    mask = rows_bytes(['#' * N] * N)
    lines = ["/* écrit par tools/machine_icons.py : images à nous de l'écran MACHINES (notes/91 §5.4) */", 'typedef unsigned int u32;', 'struct mi_bitmap { u32 vt, h, w, words; const unsigned char *bits, *mask; unsigned char flag, pad[3]; };', f'static const unsigned char mi_mask[{len(mask)}] __attribute__((aligned(4))) = {{ {arr(mask)} }};']
    for k in ORDER:
        lines.append(f'static const unsigned char mi_{k}[{N * 8}] __attribute__((aligned(4))) = {{ {arr(rows_bytes(ICONS[k]))} }};')
    lines.append(f'struct mi_bitmap mi_icons[{len(ORDER)}] = {{')
    for k in ORDER:
        lines.append(f'  {{ {VTABLE:#x}, {N}, {N}, {N + 31 >> 5}, mi_{k}, mi_mask, 0, {{0, 0, 0}} }},')
    lines.append('};')
    return '\n'.join(lines) + '\n'

def index(name):
    return ORDER.index(name)
