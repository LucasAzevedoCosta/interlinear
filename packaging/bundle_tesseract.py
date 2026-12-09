"""Monta o Tesseract que vai dentro do aplicativo, em packaging/build/tesseract/.

Parte do Tesseract já instalado na máquina de build:

- macOS: o do Homebrew (`brew install tesseract dylibbundler`). O
  dylibbundler copia as bibliotecas de que ele depende para `libs/` e troca
  os caminhos absolutos do Homebrew por `@executable_path/libs/`, para o
  binário rodar no Mac de quem não tem Homebrew. Mudar os caminhos invalida a
  assinatura, então tudo é assinado de novo: sem identidade, com a assinatura
  "ad hoc" (gratuita, sem cadastro), que o Mac com chip Apple exige para rodar
  qualquer binário.
- Windows: o do instalador da UB Mannheim (`choco install tesseract`), que já
  traz as DLLs ao lado do tesseract.exe.

Idiomas: inglês e o "osd" (orientação da página) do próprio Tesseract, e o
português do tessdata_fast (Apache-2.0), o modelo menor. Vão também os
arquivos de configuração (`configs/hocr` é o que o OCR do Interlinear usa).

No fim, roda o binário montado com `--list-langs` contra os idiomas
copiados: se uma biblioteca faltou, o build para aqui, e não no Mac de
quem baixou o app.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "build" / "tesseract"
LANGS = ("eng", "osd", "por")
# Versão marcada do repositório, para o build ser repetível.
TESSDATA_FAST = "https://github.com/tesseract-ocr/tessdata_fast/raw/4.1.0/{lang}.traineddata"
WINDOWS_SOURCE = Path(r"C:\Program Files\Tesseract-OCR")


def run(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def copy_tessdata(source: Path) -> None:
    target = OUT / "tessdata"
    target.mkdir(parents=True, exist_ok=True)
    for name in ("configs", "tessconfigs"):
        if (source / name).is_dir():
            shutil.copytree(source / name, target / name, dirs_exist_ok=True)
    for lang in LANGS:
        found = source / f"{lang}.traineddata"
        if found.is_file():
            shutil.copy2(found, target)
            continue
        url = TESSDATA_FAST.format(lang=lang)
        print("baixando", url)
        with urllib.request.urlopen(url, timeout=60) as response:  # nosec B310
            (target / f"{lang}.traineddata").write_bytes(response.read())


def is_macho(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(4) in (
            b"\xcf\xfa\xed\xfe",
            b"\xfe\xed\xfa\xcf",
            b"\xca\xfe\xba\xbe",
            b"\xce\xfa\xed\xfe",
        )


def bundle_macos() -> Path:
    prefix = Path(run("brew", "--prefix", "tesseract"))
    exe = OUT / "tesseract"
    shutil.copy2(prefix / "bin" / "tesseract", exe)
    exe.chmod(0o755)
    run(
        "dylibbundler",
        "--overwrite-files",
        "--bundle-deps",
        "--create-dir",
        "--fix-file",
        str(exe),
        "--dest-dir",
        str(OUT / "libs"),
        "--install-path",
        "@executable_path/libs/",
    )
    # Assina tudo de novo: as bibliotecas primeiro, o executável por último.
    identity = os.environ.get("MACOS_SIGN_IDENTITY") or "-"
    machos = sorted((OUT / "libs").glob("*")) + [exe]
    for path in machos:
        if path.is_file() and is_macho(path):
            run("codesign", "--force", "--sign", identity, str(path))
    copy_tessdata(prefix / "share" / "tessdata")
    return exe


def bundle_windows() -> Path:
    if not (WINDOWS_SOURCE / "tesseract.exe").is_file():
        sys.exit(f"Tesseract não encontrado em {WINDOWS_SOURCE} (choco install tesseract)")
    OUT.mkdir(parents=True, exist_ok=True)
    for path in WINDOWS_SOURCE.iterdir():
        if path.name.lower() == "tesseract.exe" or path.suffix.lower() == ".dll":
            shutil.copy2(path, OUT)
    copy_tessdata(WINDOWS_SOURCE / "tessdata")
    return OUT / "tesseract.exe"


def check(exe: Path) -> None:
    env = {**os.environ, "TESSDATA_PREFIX": str(OUT / "tessdata")}
    # Sem o Homebrew no caminho: o binário tem de se virar com o que leva.
    env.pop("DYLD_LIBRARY_PATH", None)
    result = subprocess.run(
        [str(exe), "--list-langs"], capture_output=True, text=True, env=env, check=False
    )
    found = set(result.stdout.split())
    missing = [lang for lang in LANGS if lang not in found]
    if result.returncode != 0 or missing:
        sys.exit(f"o Tesseract montado não funciona ({missing=}):\n{result.stdout}{result.stderr}")
    print(run(str(exe), "--version").splitlines()[0], "com", ", ".join(LANGS))


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    if sys.platform == "darwin":
        exe = bundle_macos()
    elif sys.platform == "win32":
        exe = bundle_windows()
    else:
        sys.exit("Só há instalador para macOS e Windows (no Linux, o Tesseract do sistema).")
    check(exe)
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"Tesseract em {OUT} ({size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
