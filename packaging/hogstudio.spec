# Builds the app folder with PyInstaller:  uv run --group build pyinstaller packaging/hogstudio.spec --noconfirm
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, copy_metadata

ROOT = Path(SPECPATH).parent
VERSION = re.search(r'__version__ = "(.+)"', (ROOT / "src/hogstudio/__init__.py").read_text())[1]
datas = [(str(ROOT / "src/hogstudio/web"), "hogstudio/web"), (str(ROOT / "src/hogstudio/fonts"), "hogstudio/fonts"),
         *((str(ROOT / f"src/hogstudio/speakers.{x}"), "hogstudio") for x in ("onnx", "json")),
         (str(ROOT / "LICENSE"), "."), (str(ROOT / "THIRD_PARTY.md"), "."), (str(ROOT / "examples/lantern-road.epub"), "examples")]
binaries, hidden = [], ["uvicorn.loops.auto", "uvicorn.protocols.http.auto", "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on"]
for name in ("kokoro_onnx", "phonemizer", "espeakng_loader", "imageio_ffmpeg", "language_tags", "segments", "csvw"):
    try:
        d, b, h = collect_all(name)
    except Exception:
        continue
    if name == "imageio_ffmpeg":                             # its FFmpeg is listed as data and as a program: keep one
        d = [x for x in d if "ffmpeg-" not in Path(x[0]).name]
        b = b or [x for x in collect_all(name)[0] if "ffmpeg-" in Path(x[0]).name]
    datas += d; binaries += b; hidden += h
for name in ("kokoro-onnx", "phonemizer", "imageio-ffmpeg"):
    datas += copy_metadata(name)

a = Analysis([str(ROOT / "packaging/launch.py")], pathex=[str(ROOT / "src")], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "torch", "scipy", "pandas", "IPython", "pytest"])
pyz = PYZ(a.pure)
icon = str(ROOT / "packaging" / ("icon.icns" if sys.platform == "darwin" else "icon.ico"))
app = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Hog Studio", console=False, icon=icon)
parts = [app]
if sys.platform != "darwin":                                 # the same program with a console, for the command line
    parts.append(EXE(pyz, a.scripts, [], exclude_binaries=True, name="hogstudio", console=True, icon=icon))
folder = COLLECT(*parts, a.binaries, a.datas, name="Hog Studio")
if sys.platform == "darwin":
    BUNDLE(folder, name="Hog Studio.app", icon=icon, bundle_identifier="com.hogstudio.app", version=VERSION,
           info_plist={"NSHighResolutionCapable": True, "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True}})
