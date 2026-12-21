# How PyInstaller builds GoDraw (F25). Run it with build.py, which gives the
# icon after "--".
import argparse
import sys

from PyInstaller.utils.hooks import collect_data_files

sys.path.insert(0, SPECPATH)
from build import EXCLUDED, kept  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--icon", required=True)
options = parser.parse_args()

# The texts, the icons, the logo, and the fonts with their licenses.
a = Analysis(
    [f"{SPECPATH}/start.py"],
    datas=collect_data_files("godraw"),
)
a.binaries = kept(a.binaries)
a.datas = kept(a.datas)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GoDraw",
    console=False,
    upx=False,
    icon=options.icon,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="GoDraw")
