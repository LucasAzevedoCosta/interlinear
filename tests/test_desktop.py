"""O aplicativo de desktop (desktop.py): o que o instalador abre.

A janela (Tk) não é testada aqui: a imagem `dev` não tem Tk, e a CI confere o
app empacotado com --no-window (packaging/, .github/workflows/instaladores.yml).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from interlinear import cli, desktop  # noqa: E402
from interlinear.core import ocr  # noqa: E402


@pytest.fixture(autouse=True)
def dados(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path / "dados"))
    # setenv antes do delenv: assim o monkeypatch registra a variável e a
    # remove no fim, mesmo que o desktop.py a crie. Um TESSDATA_PREFIX que
    # vazasse quebraria os testes de OCR de verdade.
    for name in ("INTERLINEAR_TESSERACT", "TESSDATA_PREFIX", "PATH"):
        monkeypatch.setenv(name, os.environ.get(name, ""))
    monkeypatch.delenv("INTERLINEAR_TESSERACT")
    monkeypatch.delenv("TESSDATA_PREFIX")
    return tmp_path / "dados"


def _porta_livre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((cli.HOST, 0))
        return sock.getsockname()[1]


# --------------------------------------------------------------------------
# Tesseract embutido
# --------------------------------------------------------------------------


def test_usa_o_tesseract_que_vem_no_app(tmp_path, monkeypatch):
    folder = tmp_path / "app" / "tesseract"
    (folder / "tessdata").mkdir(parents=True)
    exe = folder / ("tesseract.exe" if sys.platform == "win32" else "tesseract")
    exe.write_text("")
    monkeypatch.setattr(ocr.shutil, "which", lambda name: None)

    assert desktop.use_bundled_tesseract(tmp_path / "app")

    assert os.environ["INTERLINEAR_TESSERACT"] == str(exe)
    assert os.environ["TESSDATA_PREFIX"] == str(folder / "tessdata")
    assert ocr.tesseract_path() == str(exe)


def test_app_sem_tesseract_nao_mexe_em_nada(tmp_path):
    assert not desktop.use_bundled_tesseract(tmp_path / "app")
    assert "INTERLINEAR_TESSERACT" not in os.environ


def test_tesseract_embutido_que_sumiu_cai_no_do_sistema(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERLINEAR_TESSERACT", str(tmp_path / "nao-existe"))
    monkeypatch.setattr(ocr.shutil, "which", lambda name: "/usr/bin/tesseract")
    assert ocr.tesseract_path() == "/usr/bin/tesseract"


# --------------------------------------------------------------------------
# PATH: aberto pelo Finder, o app não acharia o Claude Code
# --------------------------------------------------------------------------


def test_path_junta_o_do_terminal_e_os_lugares_de_costume(tmp_path):
    path = desktop.user_path(
        "/usr/bin:/bin",
        platform="darwin",
        home=tmp_path,
        login_path=lambda: "/Users/x/.nvm/bin:/usr/bin",
    )
    parts = path.split(os.pathsep)

    assert parts[:3] == ["/usr/bin", "/bin", "/Users/x/.nvm/bin"]
    assert str(tmp_path / ".local/bin") in parts  # instalador oficial do Claude Code
    assert "/opt/homebrew/bin" in parts
    assert len(parts) == len(set(parts))


def test_path_no_windows_nao_roda_shell(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))

    def explode():
        raise AssertionError("no Windows não há shell de login")

    path = desktop.user_path("C:\\Windows", platform="win32", home=tmp_path, login_path=explode)
    assert str(tmp_path / "Roaming" / "npm") in path.split(os.pathsep)


def test_shell_de_login_que_falha_ou_demora_nao_trava(monkeypatch):
    def lento(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 5)

    assert desktop._login_shell_path(run=lento) == ""

    def falha(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 1, stdout="/lixo", stderr="erro")

    assert desktop._login_shell_path(run=falha) == ""


# --------------------------------------------------------------------------
# Abrir de novo: não sobe um segundo servidor
# --------------------------------------------------------------------------


class _Resposta:
    def __init__(self, body: dict):
        self.body = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


def test_acha_o_interlinear_ja_aberto_com_a_mesma_pasta(monkeypatch, dados):
    def fake(url, timeout):
        if ":8001/" in url:
            return _Resposta({"status": "ok", "data_dir": str(dados)})
        if ":8000/" in url:  # outro Interlinear (Docker), outra pasta
            return _Resposta({"status": "ok", "data_dir": "/data"})
        raise OSError("nada aqui")

    monkeypatch.setattr(desktop.urllib.request, "urlopen", fake)
    assert desktop.running_instance() == "http://127.0.0.1:8001/"


def test_nada_aberto(monkeypatch):
    def fake(url, timeout):
        raise OSError("nada aqui")

    monkeypatch.setattr(desktop.urllib.request, "urlopen", fake)
    assert desktop.running_instance() is None


def test_ja_aberto_so_abre_o_navegador(monkeypatch):
    monkeypatch.setattr(desktop, "running_instance", lambda: "http://127.0.0.1:8003/")
    opened: list[str] = []
    monkeypatch.setattr(desktop.webbrowser, "open", opened.append)
    monkeypatch.setattr(desktop.cli, "open_socket", lambda port: pytest.fail("subiu outro"))

    assert desktop.main([]) == 0
    assert opened == ["http://127.0.0.1:8003/"]


# --------------------------------------------------------------------------
# Subir o servidor
# --------------------------------------------------------------------------


def test_sobe_sem_janela_ate_o_servidor_parar(monkeypatch, dados):
    import uvicorn

    monkeypatch.setattr(desktop, "running_instance", lambda: None)
    ran: dict = {}

    def fake_run(self, sockets=None):
        ran["host"] = self.config.host
        ran["sockets"] = sockets

    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    monkeypatch.setattr(desktop.cli, "open_when_ready", lambda url, opener: True)
    monkeypatch.setattr(desktop, "run_window", lambda *a: pytest.fail("abriu janela"))
    port = _porta_livre()

    assert desktop.main(["--port", str(port), "--no-window", "--no-browser"]) == 0
    assert ran["host"] == "127.0.0.1"
    assert ran["sockets"][0].fileno() == -1  # fechado ao sair


def test_com_janela_fechar_a_janela_encerra(monkeypatch, dados):
    import uvicorn

    monkeypatch.setattr(desktop, "running_instance", lambda: None)
    stopped = {}

    def fake_run(self, sockets=None):
        import time

        while not self.should_exit:
            time.sleep(0.01)
        stopped["ok"] = True

    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    monkeypatch.setattr(desktop.cli, "open_when_ready", lambda url, opener: True)
    windows: list = []
    monkeypatch.setattr(desktop, "run_window", lambda url, folder: windows.append((url, folder)))

    assert desktop.main(["--port", str(_porta_livre()), "--no-browser"]) == 0
    assert windows and windows[0][1] == dados
    assert stopped == {"ok": True}


def test_sem_porta_livre_avisa_na_tela(monkeypatch):
    monkeypatch.setattr(desktop, "running_instance", lambda: None)
    monkeypatch.setattr(desktop.cli, "open_socket", lambda port: None)
    errors: list[str] = []
    monkeypatch.setattr(desktop, "show_error", errors.append)

    assert desktop.main(["--no-window"]) == 1
    assert "porta livre" in errors[0]


def test_servidor_que_nao_sobe_avisa_na_tela(monkeypatch):
    import uvicorn

    monkeypatch.setattr(desktop, "running_instance", lambda: None)
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: None)
    monkeypatch.setattr(desktop.cli, "open_when_ready", lambda url, opener: False)
    errors: list[str] = []
    monkeypatch.setattr(desktop, "show_error", errors.append)

    assert desktop.main(["--port", str(_porta_livre()), "--no-window"]) == 1
    assert desktop.LOG_NAME in errors[0]


def test_sem_console_a_saida_vai_para_o_arquivo(monkeypatch, dados):
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)

    path = desktop.redirect_output(dados)
    print("olá do app")
    sys.stdout.flush()

    assert path == dados / desktop.LOG_NAME
    assert "olá do app" in path.read_text(encoding="utf-8")


def test_empacotado_usa_o_tesseract_e_o_path_do_usuario(monkeypatch, tmp_path, dados):
    app = tmp_path / "Interlinear"
    folder = app / "tesseract"
    (folder / "tessdata").mkdir(parents=True)
    (folder / ("tesseract.exe" if sys.platform == "win32" else "tesseract")).write_text("")
    monkeypatch.setattr(desktop, "bundle_dir", lambda: app)
    monkeypatch.setattr(desktop, "user_path", lambda current: current + os.pathsep + "/extra")
    monkeypatch.setattr(desktop, "running_instance", lambda: "http://127.0.0.1:8000/")
    monkeypatch.setattr(desktop.webbrowser, "open", lambda url: None)
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)

    assert desktop.main([]) == 0

    assert os.environ["PATH"].endswith("/extra")
    assert os.environ["INTERLINEAR_TESSERACT"].startswith(str(folder))
    # Empacotado e com janela: a saída foi para o arquivo.
    assert (dados / desktop.LOG_NAME).is_file()
