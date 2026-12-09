# Receita do PyInstaller para o aplicativo do Interlinear (macOS e Windows).
#
# Monta a partir do pacote já instalado no Python do build (pip install .),
# e não da pasta do código: assim a interface vem de dentro do pacote, como
# no `uv tool install`, e a versão sai dos metadados dele.
#
#   python packaging/make_icons.py
#   python packaging/bundle_tesseract.py
#   pyinstaller --noconfirm --distpath dist/app --workpath build/pyinstaller packaging/interlinear.spec
#
# O passo a passo e o que cada sistema precisa estão em packaging/README.md.

import os
import sys
from importlib import metadata

from PyInstaller.utils.hooks import collect_all, copy_metadata

HERE = SPECPATH  # noqa: F821  (definido pelo PyInstaller)
BUILD = os.path.join(HERE, "build")
VERSION = metadata.version("interlinear-epub")

datas, binaries = [], []
hiddenimports = ["tkinter", "tkinter.ttk", "tkinter.messagebox"]
# Pacotes com dados ou importações dinâmicas: a interface (interlinear), os
# protocolos escolhidos em tempo de execução (uvicorn), os mapas de caracteres
# do pdfminer e a biblioteca do PDFium (pypdfium2_raw).
for package in ("interlinear", "uvicorn", "pdfminer", "pypdfium2", "pypdfium2_raw"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h
datas += copy_metadata("interlinear-epub")

# O Tesseract montado por bundle_tesseract.py. Vai como dado, inteiro: o
# executável e as bibliotecas já estão ajustados para rodar dessa pasta.
tesseract = os.path.join(BUILD, "tesseract")
if os.path.isdir(tesseract):
    datas.append((tesseract, "tesseract"))
else:
    print("AVISO: sem packaging/build/tesseract; o app sai sem OCR")

icon_name = "interlinear.icns" if sys.platform == "darwin" else "interlinear.ico"
icon = os.path.join(BUILD, icon_name)
icon = icon if os.path.isfile(icon) else None

a = Analysis(  # noqa: F821
    [os.path.join(HERE, "entry.py")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    # Ferramentas de desenvolvimento que nada no app usa.
    excludes=["pytest", "reportlab", "ruff", "bandit", "pip_audit", "PIL"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Interlinear",
    console=False,
    icon=icon,
    # Sem identidade, o PyInstaller assina "ad hoc": gratuito, sem cadastro.
    codesign_identity=os.environ.get("MACOS_SIGN_IDENTITY") or None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Interlinear")  # noqa: F821

if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name="Interlinear.app",
        icon=icon,
        bundle_identifier="io.github.lucasazevedocosta.interlinear",
        version=VERSION,
        info_plist={
            "CFBundleName": "Interlinear",
            "CFBundleDisplayName": "Interlinear",
            "CFBundleShortVersionString": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
