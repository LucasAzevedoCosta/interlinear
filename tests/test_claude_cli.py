"""Claude pela assinatura: o provedor que roda o Claude Code (`claude -p`).

Um `claude` falso, posto na frente do PATH, faz o papel da CLI: grava
os argumentos e o ambiente com que foi chamado e responde conforme FAKE_MODE.

A imagem `dev` roda como container (INTERLINEAR_IN_CONTAINER=1). Os testes de
"fora do container" (instalado no computador) desligam isso com a fixture
`instalado`; os do container ligam com `no_container`, para não depender da
imagem.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from interlinear.ai import translator as translator_module  # noqa: E402
from interlinear.ai.base import (  # noqa: E402
    Completion,
    Message,
    PlanLimitError,
    Provider,
    ProviderConfig,
    ProviderError,
    Usage,
)
from interlinear.ai.providers import _reset_time, build_provider  # noqa: E402
from interlinear.ai.translator import TranslationSettings, Translator  # noqa: E402
from interlinear.core.blocks import Block  # noqa: E402

FAKE_CLI = r"""#!{python}
import json, os, sys, time
mode = os.environ.get("FAKE_MODE", "ok")
log = os.environ["FAKE_LOG"]
stdin = sys.stdin.read()
with open(log, "a") as out:
    out.write(json.dumps({{
        "args": sys.argv[1:], "stdin": stdin, "cwd": os.getcwd(),
        "api_key": "ANTHROPIC_API_KEY" in os.environ,
        "oauth_token": "CLAUDE_CODE_OAUTH_TOKEN" in os.environ,
        "config_dir": os.environ.get("CLAUDE_CONFIG_DIR"),
    }}) + "\n")
if sys.argv[1:3] == ["auth", "logout"]:
    print("Successfully logged out from your Anthropic account."); sys.exit(0)
if sys.argv[1:3] == ["auth", "status"]:
    status = {{"loggedIn": mode != "logged_out", "authMethod": "apiKey" if mode == "api_key" else "claude.ai",
              "subscriptionType": "max", "loginExpiresAt": "2027-01-01T00:00:00Z"}}
    print(json.dumps(status)); sys.exit(0)
if mode == "slow":
    time.sleep(5)
results = {{
    "ok": (False, "⟦1⟧\nOlá."),
    "limit": (True, "Claude AI usage limit reached|1900000000"),
    "login": (True, "Invalid API key · Please run /login"),
    "boom": (True, "Something odd"),
}}
is_error, result = results.get(mode, results["ok"])
print(json.dumps({{"type": "result", "subtype": "success", "is_error": is_error, "result": result,
                  "api_error_status": None,
                  "usage": {{"input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 7}}}}))
"""


@pytest.fixture
def cli(tmp_path, monkeypatch):
    script = tmp_path / "claude"
    script.write_text(FAKE_CLI.format(python=sys.executable))
    script.chmod(0o755)
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-nao-deve-ser-usada")

    def calls() -> list[dict]:
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    return calls


@pytest.fixture
def no_container(monkeypatch):
    """Como na imagem: login no volume /claude."""
    monkeypatch.setenv("INTERLINEAR_IN_CONTAINER", "1")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/claude")


@pytest.fixture
def instalado(tmp_path, monkeypatch):
    """Instalado no computador de alguém que também usa o Claude Code.

    A pessoa tem o próprio CLAUDE_CONFIG_DIR e um token no ambiente: nenhum
    dos dois pode chegar ao Claude Code que o Interlinear roda.
    """
    from interlinear.ai import providers

    monkeypatch.delenv("INTERLINEAR_IN_CONTAINER", raising=False)
    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path / "dados"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-da-pessoa"))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "token-da-pessoa")
    # O guarda contra cliques repetidos é global ao processo.
    monkeypatch.setattr(providers, "_login_opened_at", 0.0)
    return tmp_path / "dados" / "claude"


def _provider(**config) -> Provider:
    return build_provider(ProviderConfig(kind="claude_cli", model="sonnet", **config))


def _complete(provider: Provider) -> Completion:
    messages = [Message("system", "Você é um tradutor."), Message("user", "⟦1⟧\nHello.")]
    return asyncio.run(provider.complete(messages, client=None))  # type: ignore[arg-type]


def test_traduz_pela_cli_isolada_e_sem_chave_de_api(cli):
    completion = _complete(_provider())

    assert completion.text == "⟦1⟧\nOlá."
    assert (completion.usage.input_tokens, completion.usage.output_tokens) == (15, 7)
    status, call = cli()
    assert status["args"] == ["auth", "status"]  # confere a conta antes do primeiro lote
    args = call["args"]
    assert args[:3] == ["-p", "--output-format", "json"]
    assert args[args.index("--model") + 1] == "sonnet"
    assert args[args.index("--system-prompt") + 1] == "Você é um tradutor."
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--setting-sources") + 1] == ""
    assert {"--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"} <= set(
        args
    )
    assert call["stdin"] == "⟦1⟧\nHello."
    assert "interlinear-claude-" in call["cwd"]  # pasta vazia, sem CLAUDE.md
    assert call["api_key"] is False  # a chave do ambiente não chega à CLI


def test_confere_a_conta_uma_vez_por_provedor(cli):
    provider = _provider()
    _complete(provider)
    _complete(provider)
    assert [c["args"][0] for c in cli()] == ["auth", "-p", "-p"]


@pytest.mark.parametrize(
    ("mode", "message"),
    [("logged_out", "não está logado"), ("api_key", "chave de API")],
)
def test_conta_errada_interrompe_a_tarefa(cli, monkeypatch, mode, message):
    monkeypatch.setenv("FAKE_MODE", mode)
    with pytest.raises(ProviderError, match=message) as error:
        _complete(_provider())
    assert error.value.fatal


def test_limite_do_plano_vira_pausa_com_hora(cli, monkeypatch):
    provider = _provider()
    _complete(provider)  # conta conferida
    monkeypatch.setenv("FAKE_MODE", "limit")
    with pytest.raises(PlanLimitError) as error:
        _complete(provider)
    assert error.value.resets_at == 1900000000.0


def test_login_expirado_no_meio_interrompe(cli, monkeypatch):
    provider = _provider()
    _complete(provider)
    monkeypatch.setenv("FAKE_MODE", "login")
    with pytest.raises(ProviderError, match="não está logado") as error:
        _complete(provider)
    assert error.value.fatal


def test_erro_desconhecido_pode_ser_repetido(cli, monkeypatch):
    provider = _provider()
    _complete(provider)
    monkeypatch.setenv("FAKE_MODE", "boom")
    with pytest.raises(ProviderError, match="Something odd") as error:
        _complete(provider)
    assert error.value.retryable and not error.value.fatal


def test_cli_que_nao_responde_e_interrompida(cli, monkeypatch):
    provider = _provider(timeout=0.5)
    _complete(provider)
    monkeypatch.setenv("FAKE_MODE", "slow")
    started = time.time()
    with pytest.raises(ProviderError, match="não respondeu") as error:
        _complete(provider)
    assert time.time() - started < 3
    assert error.value.retryable


def test_sem_claude_code_instalado(tmp_path, monkeypatch, no_container):
    monkeypatch.setenv("PATH", str(tmp_path / "sem-claude"))
    with pytest.raises(ProviderError, match="construída sem o Claude Code") as error:
        _complete(_provider())
    assert error.value.fatal


def test_hora_de_renovacao_pelo_texto():
    now = datetime(2026, 11, 12, 10, 0).timestamp()
    assert _reset_time("limit reached|1900000000", now) == 1900000000.0
    assert (
        _reset_time("5-hour limit reached ∙ resets 3pm", now)
        == datetime(2026, 11, 12, 15, 0).timestamp()
    )
    assert _reset_time("resets at 9:30am", now) == datetime(2026, 11, 13, 9, 30).timestamp()
    assert _reset_time("limit reached, try later", now) is None


class _LimitedOnce(Provider):
    """Bate no limite do plano na primeira chamada; depois traduz."""

    def __init__(self) -> None:
        super().__init__(ProviderConfig(kind="fake"))
        self.calls = 0

    async def complete(self, messages, *, client) -> Completion:
        self.calls += 1
        if self.calls == 1:
            raise PlanLimitError("limit reached", resets_at=time.time() + 0.2)
        return Completion(text="⟦1⟧\nOlá.\n\n⟦2⟧\nTchau.", usage=Usage(1, 1))

    async def list_models(self, *, client) -> list[str]:
        return []


def test_tarefa_espera_o_limite_renovar_e_continua(monkeypatch):
    monkeypatch.setattr(translator_module, "PLAN_LIMIT_MARGIN", 0.0)
    blocks = [Block(kind="paragraph", text="Hello."), Block(kind="paragraph", text="Bye.")]
    notes: list[str] = []

    async def run():
        async with Translator(_LimitedOnce(), TranslationSettings()) as translator:
            return await translator.translate_blocks(
                blocks, on_progress=lambda p: notes.append(p.current_note)
            )

    progress = asyncio.run(run())

    assert (progress.done, progress.failed) == (2, 0)
    assert [b.translated for b in blocks] == ["Olá.", "Tchau."]
    assert notes[0].startswith("Limite do plano atingido. Continua às")
    assert notes[-1] == ""


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from interlinear.deps import reset_caches

    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path / "dados"))
    reset_caches()
    from interlinear.main import app

    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client
    reset_caches()


def _status(api) -> dict:
    return api.get("/api/claude/status").json()["claude"]


def test_status_logado_mostra_plano_e_validade(cli, api, no_container, monkeypatch):
    from interlinear.ai import providers

    monkeypatch.setattr(providers, "terminal_launcher", lambda: None)
    status = _status(api)
    assert status == {
        "installed": True,
        "container": True,
        # No container não há janela para abrir: o caminho é a aba Exec.
        "can_open_terminal": False,
        "config_dir": "/claude",
        "login_command": "claude auth login",
        "logged_in": True,
        "subscription": True,
        "plan": "max",
        "expires_at": "2027-01-01T00:00:00Z",
        "error": "",
    }
    # Só o status: nada de pedido ao modelo.
    assert [c["args"][:2] for c in cli()] == [["auth", "status"]]


@pytest.mark.parametrize(
    ("mode", "logged_in", "subscription"),
    [("logged_out", False, False), ("api_key", True, False)],
)
def test_status_sem_a_assinatura(cli, api, monkeypatch, mode, logged_in, subscription):
    monkeypatch.setenv("FAKE_MODE", mode)
    status = _status(api)
    assert (status["logged_in"], status["subscription"]) == (logged_in, subscription)


def test_status_sem_claude_code(api, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "sem-claude"))
    status = _status(api)
    assert (status["installed"], status["logged_in"]) == (False, False)


def test_deslogado_ensina_o_caminho_do_docker_desktop(cli, monkeypatch, no_container):
    monkeypatch.setenv("FAKE_MODE", "logged_out")
    with pytest.raises(ProviderError, match="aba Exec"):
        _complete(_provider())


def test_testar_conexao_mostra_o_plano(cli, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from interlinear.deps import reset_caches

    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path / "dados"))
    reset_caches()
    from interlinear.main import app

    with TestClient(app, base_url="http://127.0.0.1") as client:
        created = client.post(
            "/api/providers", json={"kind": "claude_cli", "label": "Claude", "model": "haiku"}
        ).json()["provider"]
        assert created["has_key"] is False
        result = client.post(f"/api/providers/{created['id']}/test").json()
        models = client.get(f"/api/providers/{created['id']}/models").json()["models"]
    reset_caches()

    assert result["ok"] and result["plan"] == "max"
    assert [m["id"] for m in models] == ["haiku", "sonnet", "opus"]
    assert all(m["note"] for m in models)


def test_perfil_da_assinatura_nao_guarda_chave(api):
    created = api.post(
        "/api/providers",
        json={"kind": "claude_cli", "label": "Claude", "model": "sonnet", "api_key": "sk-nao"},
    ).json()["provider"]

    assert created["has_key"] is False
    assert not created["key_hint"]


# --------------------------------------------------------------------------
# Instalado no computador: o login do Interlinear, separado do da pessoa
# --------------------------------------------------------------------------


def test_no_container_o_login_e_o_do_volume(cli, no_container):
    _complete(_provider())

    assert {c["config_dir"] for c in cli()} == {"/claude"}


def test_instalado_usa_a_pasta_do_interlinear_e_nao_a_da_pessoa(cli, instalado):
    _complete(_provider())

    calls = cli()
    assert {c["config_dir"] for c in calls} == {str(instalado)}
    # Nem o token da pessoa nem a chave de API chegam ao Claude Code.
    assert not any(c["oauth_token"] or c["api_key"] for c in calls)
    assert instalado.is_dir()
    if sys.platform != "win32":
        assert instalado.stat().st_mode & 0o777 == 0o700


def test_instalado_deslogado_manda_para_o_botao(cli, instalado, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "logged_out")
    with pytest.raises(ProviderError, match="Entrar com a conta Claude"):
        _complete(_provider())


def test_instalado_sem_claude_code_ensina_a_instalar(tmp_path, monkeypatch, instalado):
    monkeypatch.setenv("PATH", str(tmp_path / "sem-claude"))
    with pytest.raises(ProviderError, match="não está instalado nesta máquina"):
        _complete(_provider())


def test_comando_manual_leva_a_pasta_do_interlinear(instalado):
    from interlinear.ai.providers import claude_login_command

    folder = str(instalado)
    assert claude_login_command(platform="darwin") == (
        f"CLAUDE_CONFIG_DIR={folder} claude auth login"
        if " " not in folder
        else f"CLAUDE_CONFIG_DIR='{folder}' claude auth login"
    )
    relogin = claude_login_command(relogin=True, platform="linux")
    assert relogin.count("CLAUDE_CONFIG_DIR=") == 2
    assert relogin.index("auth logout") < relogin.index("auth login")
    assert claude_login_command(platform="win32") == (
        f"$env:CLAUDE_CONFIG_DIR = '{folder}'; claude auth login"
    )


def test_comando_manual_com_espaco_e_aspas_na_pasta(instalado, monkeypatch, tmp_path):
    from interlinear.ai.providers import claude_login_command

    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path / "Application Support" / "d'Ávila"))
    unix = claude_login_command(platform="darwin")
    windows = claude_login_command(platform="win32")

    import shlex

    assert shlex.split(unix)[0] == (
        f"CLAUDE_CONFIG_DIR={tmp_path}/Application Support/d'Ávila/claude"
    )
    assert "d''Ávila" in windows


# --------------------------------------------------------------------------
# Entrar: a janela de terminal que o botão do site abre
# --------------------------------------------------------------------------

# Faz o papel do Terminal.app (ou do gnome-terminal): só anota o que recebeu.
FAKE_TERMINAL = r"""#!{python}
import os, sys
with open(os.environ["FAKE_TERMINAL_LOG"], "a") as out:
    out.write("\t".join(sys.argv[1:]) + "\n")
"""


@pytest.fixture
def terminal(tmp_path, monkeypatch, instalado):
    """Um terminal falso no lugar do do sistema, instalado no computador."""
    from interlinear.ai import providers

    launcher = tmp_path / "terminal-falso"
    launcher.write_text(FAKE_TERMINAL.format(python=sys.executable))
    launcher.chmod(0o755)
    log = tmp_path / "terminal.log"
    monkeypatch.setenv("FAKE_TERMINAL_LOG", str(log))
    monkeypatch.setattr(providers, "terminal_launcher", lambda: [str(launcher)])

    def opened() -> list[str]:
        return log.read_text().splitlines() if log.exists() else []

    return opened


def _login_script(tmp_path) -> Path:
    name = "entrar-no-claude.bat" if sys.platform == "win32" else "entrar-no-claude.command"
    return tmp_path / "dados" / name


# O que segura a janela aberta depois do login, para o usuário ler o resultado.
PAUSE = "pause" if sys.platform == "win32" else "read -r _"


def test_botao_abre_o_login_do_claude_code_numa_janela(cli, api, terminal, instalado, tmp_path):
    body = api.post("/api/claude/login").json()

    assert body["login"]["already_open"] is False
    # A janela foi aberta com o script, e o script chama o binário oficial.
    script = _login_script(tmp_path)
    assert terminal() == [str(script)]
    content = script.read_text()
    assert "auth login" in content and "auth logout" not in content
    # Com a pasta de login do Interlinear, não a do Claude Code da pessoa.
    assert str(instalado) in content
    assert "claude-da-pessoa" not in content
    # A janela não pode fechar sozinha: o usuário precisa ler o resultado.
    assert PAUSE in content
    # Abrir a janela não fala com o modelo: só o status, para saber se precisa sair antes.
    assert [c["args"][:2] for c in cli()] == [["auth", "status"], ["auth", "status"]]


def test_script_de_login_entra_na_pasta_do_interlinear(cli, api, terminal, instalado, tmp_path):
    """Roda o script de verdade (sem o `read` final) e confere quem o Claude Code viu."""
    if sys.platform == "win32":
        pytest.skip("o script do Windows é um .bat")
    import subprocess

    api.post("/api/claude/login")
    script = _login_script(tmp_path).read_text().replace("read -r _\n", "")
    subprocess.run(["sh", "-c", script], check=True, capture_output=True)

    login = [c for c in cli() if c["args"][:2] == ["auth", "login"]]
    assert len(login) == 1
    assert login[0]["config_dir"] == str(instalado)
    assert not login[0]["oauth_token"] and not login[0]["api_key"]


def test_status_diz_que_da_para_entrar_por_aqui(cli, api, terminal, instalado):
    status = _status(api)
    assert status["can_open_terminal"] is True
    assert status["container"] is False
    assert status["config_dir"] == str(instalado)
    assert str(instalado) in status["login_command"]


def test_dois_cliques_nao_abrem_duas_janelas(cli, api, terminal):
    first = api.post("/api/claude/login").json()["login"]
    second = api.post("/api/claude/login").json()["login"]

    assert (first["already_open"], second["already_open"]) == (False, True)
    assert len(terminal()) == 1


def test_entrar_por_cima_de_chave_de_api_sai_antes(cli, api, terminal, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "api_key")

    api.post("/api/claude/login")

    assert "auth logout" in _login_script(tmp_path).read_text()
    assert "auth logout" in _status(api)["login_command"]


def test_no_container_o_botao_nao_existe_e_a_rota_manda_para_o_exec(cli, api, no_container):
    assert _status(api)["can_open_terminal"] is False
    response = api.post("/api/claude/login")
    assert response.status_code == 400
    assert "aba Exec" in response.json()["detail"]


def test_entrar_sem_claude_code_instalado(api, terminal, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "sem-claude"))

    response = api.post("/api/claude/login")

    assert response.status_code == 400
    assert "não está instalado nesta máquina" in response.json()["detail"]
    assert terminal() == []


def test_sem_terminal_para_abrir_ensina_o_comando(cli, api, instalado, monkeypatch):
    from interlinear.ai import providers

    monkeypatch.setattr(providers, "terminal_launcher", lambda: None)

    response = api.post("/api/claude/login")

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "claude auth login" in detail and str(instalado) in detail


def test_sair_desloga_so_a_pasta_do_interlinear(cli, api, instalado):
    body = api.post("/api/claude/logout").json()

    logout = [c for c in cli() if c["args"][:2] == ["auth", "logout"]]
    assert len(logout) == 1
    assert logout[0]["config_dir"] == str(instalado)
    assert "claude" in body


def test_entrar_e_sair_exigem_a_origem_local(cli, api, instalado):
    for route in ("/api/claude/login", "/api/claude/logout"):
        response = api.post(route, headers={"Origin": "https://site-malicioso.example"})
        assert response.status_code == 403
    assert cli() == []
