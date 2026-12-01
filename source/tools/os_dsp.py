import pathlib
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from mtlib import aplib, container, syx
OFFICIAL = {'1.42': 'ded3c59fdb909eb9e2c3307b30a486452c8fa6947b12c14e0ce35a187b7f37c1', '1.41': '8e2488f462c4a5656396a895f113bcd415e9900fa8709340dccf45d4cb9ed19e'}
DSP_SHA256 = 'daf6451cf9587c0b628e901b7bb6b25f4e2633d448c534c0c181dd35ec783bc2'
PRODUCT, V, C0 = (22, 53, 44)
