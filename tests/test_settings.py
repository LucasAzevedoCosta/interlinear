"""Preferências e guarda das chaves de API."""

from __future__ import annotations

import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from interlinear.config import (  # noqa: E402
    ProviderProfile,
    Settings,
    SettingsStore,
    data_root,
    default_data_dir,
)
from interlinear.deps import reset_caches  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path))
    for name in ("OPENAI", "ANTHROPIC", "GOOGLE", "COMPAT"):
        monkeypatch.delenv(f"INTERLINEAR_{name}_KEY", raising=False)
    reset_caches()
    from interlinear.main import app

    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client
    reset_caches()


def _add_provider(client, **extra):
    payload = {"kind": "openai", "model": "m", "api_key": "sk-secreta-1234", **extra}
    response = client.post("/api/providers", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_api_nunca_devolve_a_chave_inteira(client):
    created = _add_provider(client)

    for body in (created, client.get("/api/settings").json()):
        assert "sk-secreta-1234" not in str(body)

    provider = client.get("/api/settings").json()["settings"]["providers"][0]
    assert "api_key" not in provider
    assert provider["has_key"] is True
    assert provider["key_hint"] == "…1234"


def test_arquivo_de_chaves_so_o_dono_le(client, tmp_path):
    _add_provider(client)

    mode = stat.S_IMODE((tmp_path / "settings.json").stat().st_mode)
    assert mode == 0o600


def test_variavel_de_ambiente_tem_prioridade(monkeypatch):
    settings = Settings()
    profile = ProviderProfile(id="p", label="p", kind="openai", api_key="da-tela")

    assert settings.resolved_key(profile) == "da-tela"
    monkeypatch.setenv("INTERLINEAR_OPENAI_KEY", "do-ambiente")
    assert settings.resolved_key(profile) == "do-ambiente"

    # Tipos sem variável própria (locais) usam a chave salva.
    local = ProviderProfile(id="l", label="l", kind="ollama", api_key="")
    assert settings.resolved_key(local) == ""


def test_pasta_de_dados_vem_da_variavel(monkeypatch, tmp_path):
    # É assim no container: o Dockerfile define /data.
    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path / "dados"))
    assert data_root() == tmp_path / "dados"


def test_sem_variavel_usa_a_pasta_de_dados_do_sistema(monkeypatch, tmp_path):
    monkeypatch.delenv("INTERLINEAR_DATA_DIR", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    assert default_data_dir("darwin") == tmp_path / "Library/Application Support/Interlinear"
    assert default_data_dir("linux") == tmp_path / ".local/share/interlinear"
    assert default_data_dir("win32") == tmp_path / "AppData/Local/Interlinear"
    assert data_root() == default_data_dir()


def test_pasta_de_dados_respeita_as_variaveis_do_sistema(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    assert default_data_dir("linux") == tmp_path / "xdg/interlinear"
    assert default_data_dir("win32") == tmp_path / "local/Interlinear"


def test_preferencias_corrompidas_nao_impedem_de_abrir(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{ isto não é json", encoding="utf-8")

    settings = SettingsStore(path).load()
    assert settings.providers == []
    assert settings.target_language == "português brasileiro"


def test_preferencias_numericas_sao_limitadas(client):
    response = client.put(
        "/api/settings",
        json={"concurrency": 99, "batch_chars": 10, "context_blocks": -3},
    )
    settings = response.json()["settings"]
    assert settings["concurrency"] == 16
    assert settings["batch_chars"] == 500
    assert settings["context_blocks"] == 0


def test_glossario_ignora_termos_vazios(client):
    response = client.put("/api/settings", json={"glossary": {"Shire": "Condado", "  ": "x"}})
    assert response.json()["settings"]["glossary"] == {"Shire": "Condado"}


def test_apagar_o_provedor_ativo_escolhe_outro(client):
    first = _add_provider(client)["provider"]["id"]
    second = _add_provider(client, api_key="sk-outra-9999")["provider"]["id"]

    settings = client.delete(f"/api/providers/{first}").json()["settings"]
    assert settings["active_provider_id"] == second


@pytest.fixture
def listed_keys(monkeypatch):
    """Troca a listagem da OpenAI por uma que só anota a chave recebida."""
    from interlinear.ai import providers
    from interlinear.ai.base import ModelInfo

    keys: list[str] = []

    async def fake_list(self, *, client):
        keys.append(self.config.api_key)
        return [ModelInfo("gpt-x")]

    monkeypatch.setattr(providers.OpenAICompatProvider, "list_models", fake_list)
    return keys


def test_lista_modelos_antes_de_salvar(client, listed_keys):
    response = client.post("/api/providers/models", json={"kind": "openai", "api_key": "sk-nova"})
    assert response.json()["models"][0]["id"] == "gpt-x"
    assert listed_keys == ["sk-nova"]


def test_lista_modelos_com_a_chave_guardada_ao_editar(client, listed_keys):
    provider_id = _add_provider(client)["provider"]["id"]

    client.post("/api/providers/models", json={"kind": "openai", "provider_id": provider_id})
    # Trocar o serviço no formulário não leva a chave guardada para o outro.
    client.post(
        "/api/providers/models",
        json={"kind": "openai_compat", "provider_id": provider_id, "base_url": "http://x/v1"},
    )
    assert listed_keys == ["sk-secreta-1234", ""]
