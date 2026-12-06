"""O comando `interlinear` e a interface dentro do pacote instalado."""

from __future__ import annotations

import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from interlinear import cli  # noqa: E402
from interlinear import main as main_module  # noqa: E402


def _ocupa(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((cli.HOST, port))
    sock.listen()
    return sock


def _porta_livre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((cli.HOST, 0))
        return sock.getsockname()[1]


def test_escuta_so_na_propria_maquina(monkeypatch):
    port = _porta_livre()
    sock = cli.open_socket(port)
    try:
        assert sock.getsockname() == (cli.HOST, port)
        assert cli.HOST == "127.0.0.1"
    finally:
        sock.close()


def test_sem_porta_escolhida_pula_a_ocupada(monkeypatch):
    port = _porta_livre()
    monkeypatch.setattr(cli, "DEFAULT_PORT", port)
    busy = _ocupa(port)
    try:
        sock = cli.open_socket(None)
        try:
            assert sock.getsockname()[1] == port + 1
        finally:
            sock.close()
    finally:
        busy.close()


def test_porta_escolhida_ocupada_nao_troca_por_outra(monkeypatch):
    port = _porta_livre()
    busy = _ocupa(port)
    try:
        assert cli.open_socket(port) is None
    finally:
        busy.close()


def test_avisa_quando_nao_ha_porta(monkeypatch, capsys):
    monkeypatch.setattr(cli, "open_socket", lambda port: None)

    assert cli.main(["--port", "8123", "--no-browser"]) == 1
    assert "8123 já está em uso" in capsys.readouterr().err


def test_sobe_o_servidor_com_o_socket_e_sem_navegador(monkeypatch, tmp_path, capsys):
    import uvicorn

    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("INTERLINEAR_PORT", raising=False)
    started: dict = {}

    def fake_run(self, sockets=None):
        started["config"] = self.config
        started["sockets"] = sockets

    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    opened: list = []
    monkeypatch.setattr(cli, "open_when_ready", lambda *a, **k: opened.append(a))
    port = _porta_livre()

    assert cli.main(["--port", str(port), "--no-browser"]) == 0

    assert started["config"].host == "127.0.0.1"
    assert started["config"].port == port
    assert started["sockets"][0].fileno() == -1  # fechado ao sair
    assert opened == []
    out = capsys.readouterr().out
    assert f"http://127.0.0.1:{port}/" in out
    assert str(tmp_path) in out


def test_porta_da_variavel_de_ambiente(monkeypatch):
    import uvicorn

    port = _porta_livre()
    monkeypatch.setenv("INTERLINEAR_PORT", str(port))
    seen: dict = {}
    monkeypatch.setattr(
        uvicorn.Server, "run", lambda self, sockets=None: seen.update(port=self.config.port)
    )

    assert cli.main(["--no-browser"]) == 0
    assert seen["port"] == port


def test_abre_o_navegador_quando_o_servidor_responde(monkeypatch):
    calls: list[str] = []

    class Resposta:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    tentativas = iter([OSError("ainda subindo"), Resposta()])

    def fake_urlopen(url, timeout):
        calls.append(url)
        item = next(tentativas)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(cli.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    opened: list[str] = []

    assert cli.open_when_ready("http://127.0.0.1:8000/", opener=opened.append)
    assert calls == ["http://127.0.0.1:8000/api/health"] * 2
    assert opened == ["http://127.0.0.1:8000/"]


def test_interface_dentro_do_pacote_tem_prioridade(monkeypatch, tmp_path):
    pacote = tmp_path / "site-packages" / "interlinear"
    (pacote / "frontend").mkdir(parents=True)
    monkeypatch.setattr(main_module, "__file__", str(pacote / "main.py"))

    assert main_module.find_frontend() == pacote / "frontend"


def test_no_codigo_fonte_a_interface_fica_ao_lado_do_backend():
    assert main_module.find_frontend() == ROOT / "frontend"
    assert (main_module.find_frontend() / "index.html").is_file()
