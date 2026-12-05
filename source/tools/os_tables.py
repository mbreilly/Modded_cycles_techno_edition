import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from mtlib import aplib
TABLES = {'pitch': (2407828, 4), 'dec': (2408340 + 400, 12), 'hold': (2410388 + 800, 8), 'dirt': (2414484, 4)}
