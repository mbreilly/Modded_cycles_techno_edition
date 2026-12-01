import pathlib
import sys
HERE = pathlib.Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(HERE))
from mtlib import aplib, container
from mtlib.syx import unwrap

def main_os_from_syx(path):
    stream, _ = unwrap(pathlib.Path(path).read_bytes())
    c = container.parse(stream)
    s3 = next((s for s in c['sections'] if s['id'] == 3))
    return aplib.depack(c['blob'][s3['off']:s3['off'] + s3['size']])[0]
