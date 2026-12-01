import argparse
import json
import pathlib
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sprites
import usb_steady
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
OUT = DEV / '96-usb-recover.json'
AT = 1075380068
MARGIN = 9

def build_tweak():
    old, osyms = usb_steady.assemble('feed.S', usb_steady.FEED_AT)
    new, nsyms = usb_steady.assemble('feed.S', AT, (f'RECOVER={MARGIN}',))
    lo, n = sprites.zone(AT)
    if lo != AT or len(new) > n:
        raise SystemExit(f'!! feed.S avec RECOVER : {len(new)} o, masque de {n} o')
    writes = [{'off': AT - usb_steady.BASE, 'old': None, 'new': new.hex()}, sprites.redirect_write(AT)]
    writes += [{'off': va - usb_steady.BASE, 'old': '4eb9' + f'{osyms[sym]:08x}', 'new': '4eb9' + f'{nsyms[sym]:08x}'} for va, _, sym in usb_steady.HOOKS]
    return (writes, len(new))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True, help="model-cycles_OS1.13.syx officiel (octets d'origine du masque)")
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    sys.path.insert(0, str(HERE / 'emu'))
    import os_file as T
    stock = T.main_os_from_syx(args.cycles)
    writes, size = build_tweak()
    o = writes[0]['off']
    writes[0]['old'] = stock[o:o + size].hex()
    tweak = {'id': 'usb-recover', 'order': 96, 'name': 'Audio USB : la file se rattrape après un bloc trop long', 'description': ["L'envoi à l'USB à heure fixe (notes/35) qui rattrape la file quand un bloc a débordé (calcul au-delà de 100 %) : sans cela, en 6 canaux, quelques débordements suffisent à faire déborder le ring de 9 cases, et le son USB reste haché jusqu'au prochain démarrage du flux.", f"Si la file dépasse sa cible de plus de {MARGIN} trames, l'envoi saute ce qu'il faut pour y revenir (un petit saut sur les pistes USB). feed.S assemblé avec RECOVER, dans le masque 34x34 0x4018ff64.", "S'applique par-dessus mod-settings, qui porte l'envoi à heure fixe (usb_steady.py). Généré par tools/gen_usb_recover.py."], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'status': 'experimental', 'requires': ['mod-settings'], 'writes': sorted(writes, key=lambda w: w['off'])}
    text = json.dumps(tweak, indent=1, ensure_ascii=False) + '\n'
    if args.check:
        ok = OUT.exists() and OUT.read_text(encoding='utf-8') == text
        print(f"  {OUT.name} {('est à jour' if ok else 'NE CORRESPOND PAS')}")
        raise SystemExit(0 if ok else 1)
    OUT.write_text(text, encoding='utf-8')
    print(f'  écrit : {OUT.relative_to(HERE.parent)} ({size} o de code)')
if __name__ == '__main__':
    main()
