"""Sobe o comando `interlinear` já instalado e confere que o app responde.

Usado pelo teste da instalação: no container (tests/instalacao.sh) e na CI em
Linux, macOS e Windows, fora do container. Não importa nada do Interlinear de
propósito: confere o pacote instalado, de fora, como quem o usa.

    python tests/instalacao_smoke.py [caminho do comando interlinear]

Para o aplicativo empacotado (packaging/), o caminho é o executável do app,
e duas variáveis ajustam a conferência:

    INTERLINEAR_SMOKE_ARGS="--no-window"   argumentos a mais (sem a janela)
    INTERLINEAR_SMOKE_REQUIRE_OCR=1        o Tesseract embutido tem de rodar,
                                           com português e inglês

Sem INTERLINEAR_DATA_DIR, o app tem de usar a pasta de dados do sistema; a
conta abaixo é feita aqui de novo, sem olhar o código, para pegar diferença.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PORT = 8765


def expected_data_dir() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "Interlinear"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Interlinear"
    return Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "interlinear"


def get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=5) as response:
        return response.read()


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else shutil.which("interlinear")
    if not command:
        sys.exit("o comando interlinear não está no PATH")
    # Absoluto: o app roda com outra pasta de trabalho (cwd, abaixo), e no
    # macOS e no Linux um caminho relativo seria lido a partir dela.
    if os.sep in command or "/" in command:
        command = str(Path(command).resolve())
    print("comando:", command)
    print(subprocess.run([command, "--version"], capture_output=True, text=True).stdout.strip())

    env = {k: v for k, v in os.environ.items() if k != "INTERLINEAR_DATA_DIR"}
    log = Path(os.environ.get("RUNNER_TEMP") or Path.home()) / "interlinear-smoke.log"
    with log.open("w") as out:
        process = subprocess.Popen(
            [
                command,
                "--no-browser",
                "--port",
                str(PORT),
                *shlex.split(os.environ.get("INTERLINEAR_SMOKE_ARGS", "")),
            ],
            env=env,
            cwd=Path.home(),  # longe do código-fonte
            stdout=out,
            stderr=subprocess.STDOUT,
        )
    base = f"http://127.0.0.1:{PORT}"
    try:
        for _ in range(120):
            try:
                health = json.loads(get(f"{base}/api/health"))
                break
            except OSError:
                if process.poll() is not None:
                    sys.exit(f"o app saiu com código {process.returncode}")
                time.sleep(0.5)
        else:
            sys.exit("o app não respondeu em 60s")

        expected = expected_data_dir()
        assert Path(health["data_dir"]) == expected, (health, expected)
        assert expected.is_dir(), "a pasta de dados não foi criada"
        assert b"<html" in get(f"{base}/").lower(), "a interface não foi servida"
        get(f"{base}/app.js")
        options = json.loads(get(f"{base}/api/imports/options"))
        if os.environ.get("INTERLINEAR_SMOKE_REQUIRE_OCR") == "1":
            # As opções rodam o `tesseract --list-langs` de verdade: se uma
            # biblioteca do Tesseract embutido faltou, a lista vem vazia.
            ocr = options["ocr"]
            assert ocr["available"], ocr
            assert {"por", "eng"} <= set(ocr["languages"]), ocr
        print("health ok, dados em", health["data_dir"], "e interface servida")
        print(
            "OCR:", "disponível" if options["ocr"]["available"] else options["ocr"]["install_hint"]
        )
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
        print(log.read_text(errors="replace"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
