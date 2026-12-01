from stock import OS
BASE = 1073742848
HALVE = 1074429482
OLD = OS('a7a2a:14:19f827bc44bd06c2')
NEW = '41e900802211e28122c1b3c866f6'
NOTE = 'Boucle des voix : division des pistes par 2 plus courte (tools/voice_loop.py, notes/36), mêmes valeurs.'

def writes():
    return [{'off': HALVE - BASE, 'old': OLD, 'new': NEW}]

def add_to(tweak):
    taken = [(w['off'], w['off'] + len(w['new']) // 2) for w in tweak['writes']]
    for w in writes():
        a, b = (w['off'], w['off'] + len(w['new']) // 2)
        if any((a < y and x < b for x, y in taken)):
            raise SystemExit(f"!! boucle des voix : 0x{a + BASE:08x} déjà écrit par {tweak['id']}")
    tweak['writes'] = sorted(tweak['writes'] + writes(), key=lambda w: w['off'])
    tweak['description'] = tweak['description'] + [NOTE]
    return tweak
