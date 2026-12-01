"""The official Model:Cycles OS 1.13 bytes the generators need, read from YOUR file at start-up.

The public sources quote no byte of Elektron's firmware: where a generator checks or keeps original bytes, it names
them OS("offset:length:sha256 prefix") and this module reads them from the MAIN OS of the .syx given with --cycles
(or MC_CYCLES), checking the fingerprint.
"""
import hashlib
import os
import pathlib
import sys

_IMG = None


def _image():
    global _IMG
    if _IMG is None:
        path = os.environ.get("MC_CYCLES")
        if "--cycles" in sys.argv:
            path = sys.argv[sys.argv.index("--cycles") + 1]
        if not path:
            raise SystemExit("!! give the official model-cycles_OS1.13.syx with --cycles (or MC_CYCLES)")
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import os_file
        _IMG = os_file.main_os_from_syx(path)
    return _IMG


def OS(fp):
    off, n, sha = fp.split(":")
    b = _image()[int(off, 16):int(off, 16) + int(n)]
    if hashlib.sha256(b).hexdigest()[:len(sha)] != sha:
        raise SystemExit(f"!! {fp}: not the official MAIN OS 1.13")
    return b.hex()
