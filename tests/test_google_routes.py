"""Rotas do login com Google e o envio ao Kindle pela Gmail API, ponta a ponta.

Servidor do Google falso (tests/google_falso.py), chaveiro em memória e o
app "fora do Docker" (sem INTERLINEAR_IN_CONTAINER), que é onde o login vale.
"""

from __future__ import annotations

import json
import sys
import time
from email import message_from_bytes, policy
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import chaveiro_falso
import pytest
from google_falso import CLIENT_ID, EMAIL, FakeGoogle

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from interlinear.core.blocks import Block, Chapter, Document  # noqa: E402
from interlinear.deps import get_store, reset_caches  # noqa: E402
from interlinear.integrations import google_auth  # noqa: E402
from interlinear.routes import google as google_routes  # noqa: E402
from interlinear.routes import kindle as kindle_routes  # noqa: E402

KINDLE = {"label": "Kindle da sala", "address": "leitora_abc@kindle.com"}


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(google_auth, "transport", fake.transport)
    return fake


@pytest.fixture
def aberto(monkeypatch):
    """URLs que a rota de login mandaria abrir no navegador."""
    urls: list[str] = []
    monkeypatch.setattr(google_routes, "open_browser", urls.append)
    return urls


@pytest.fixture
def client(tmp_path, monkeypatch, google, aberto):
    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("INTERLINEAR_IN_CONTAINER", raising=False)
    monkeypatch.setenv("INTERLINEAR_GOOGLE_CLIENT_ID", CLIENT_ID)
    reset_caches()
    google_auth.reset()
    from interlinear.main import app

    with chaveiro_falso.usar(), TestClient(app, base_url="http://127.0.0.1:8123") as test_client:
        yield test_client
    google_auth.reset()
    reset_caches()


def _login(client, aberto) -> str:
    response = client.post("/api/google/login")
    assert response.status_code == 200, response.text
    url = response.json()["url"]
    assert aberto == [url]
    params = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    callback = client.get(
        "/oauth/google/callback", params={"state": params["state"], "code": "4/0Acodigo"}
    )
    assert callback.status_code == 200, callback.text
    return callback.text


def _wait(client, job_id: str) -> dict:
    deadline = time.time() + 10
    while time.time() < deadline:
        job = client.get(f"/api/kindle/jobs/{job_id}").json()["job"]
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError("o envio não terminou")


def test_status_desconectado(client):
    assert client.get("/api/google/status").json() == {
        "available": True,
        "reason": "",
        "connected": False,
        "email": "",
    }


def test_login_pelo_navegador(client, aberto, google):
    page = _login(client, aberto)
    assert "Pronto, pode voltar ao Interlinear" in page
    assert EMAIL in page
    params = {k: v[0] for k, v in parse_qs(urlsplit(aberto[0]).query).items()}
    # Sempre 127.0.0.1, na porta em que o app está.
    assert params["redirect_uri"] == "http://127.0.0.1:8123/oauth/google/callback"
    assert client.get("/api/google/status").json()["email"] == EMAIL
    (form,) = google.token_requests("authorization_code")
    assert form["redirect_uri"] == params["redirect_uri"]


def test_callback_com_state_errado_mostra_pagina_de_erro(client):
    client.post("/api/google/login")
    response = client.get(
        "/oauth/google/callback", params={"state": "<script>x</script>", "code": "c"}
    )
    assert response.status_code == 400
    assert "Comece o login de novo" in response.text
    assert "<script>" not in response.text


def test_callback_cancelado(client, aberto):
    client.post("/api/google/login")
    state = parse_qs(urlsplit(aberto[0]).query)["state"][0]
    response = client.get(
        "/oauth/google/callback", params={"state": state, "error": "access_denied"}
    )
    assert response.status_code == 400
    assert "cancelado" in response.text


def test_callback_de_outro_host_e_barrado(client):
    response = client.get(
        "/oauth/google/callback", params={"state": "x"}, headers={"Host": "evil.example"}
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Host não permitido"


def test_sair(client, aberto, google):
    _login(client, aberto)
    response = client.post("/api/google/logout")
    assert response.json() == {"ok": True, "warning": ""}
    assert client.get("/api/google/status").json()["connected"] is False
    assert len(google.of("oauth2.googleapis.com/revoke")) == 1


def test_token_nunca_vai_para_o_disco_nem_para_as_respostas(client, aberto, tmp_path):
    _login(client, aberto)
    client.put(
        "/api/kindle/settings", json={"destinations": [KINDLE], "method": "google"}
    ).raise_for_status()
    refresh = google_auth.get_auth()._load_account()["refresh_token"]
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert refresh not in path.read_text("utf-8", errors="ignore"), path
    for url in ("/api/google/status", "/api/kindle/settings", "/api/settings"):
        assert refresh not in client.get(url).text


def test_envio_pela_gmail(client, aberto, google):
    _login(client, aberto)
    settings = client.put(
        "/api/kindle/settings", json={"destinations": [KINDLE], "method": "google"}
    ).json()["kindle"]
    assert settings["method"] == "google"

    document = Document(
        title="Alice",
        chapters=[Chapter(title="Um", blocks=[Block(kind="paragraph", text="Down.")])],
    )
    project_id = get_store().create(document, source_kind="epub", source_filename="a.epub").id
    limites: list = []
    original = kindle_routes.check_epub

    def espiao(path, max_bytes=None):
        limites.append(max_bytes)
        return original(path, max_bytes=max_bytes)

    kindle_routes.check_epub = espiao
    try:
        response = client.post(
            f"/api/projects/{project_id}/send-to-kindle",
            json={"layout": "original", "destination_id": settings["destinations"][0]["id"]},
        )
        assert response.status_code == 200, response.text
        job = _wait(client, response.json()["job"]["id"])
    finally:
        kindle_routes.check_epub = original

    assert job["status"] == "done", job
    assert limites == [25_000_000]
    (request,) = google.of("gmail.googleapis.com")
    message = message_from_bytes(request.content, policy=policy.default)
    assert message["From"] == EMAIL
    assert message["To"] == "leitora_abc@kindle.com"
    assert message["Subject"] == "Alice"

    history = json.loads(
        (get_store().project_dir(project_id) / "kindle-envios.json").read_text("utf-8")
    )
    assert history["sends"][0]["method"] == "google"
    assert history["sends"][0]["from"] == EMAIL


def test_envio_pela_gmail_sem_conta(client):
    settings = client.put(
        "/api/kindle/settings", json={"destinations": [KINDLE], "method": "google"}
    ).json()["kindle"]
    document = Document(title="A", chapters=[Chapter(title="Um", blocks=[])])
    project_id = get_store().create(document, source_kind="epub", source_filename="a.epub").id
    response = client.post(
        f"/api/projects/{project_id}/send-to-kindle",
        json={"layout": "original", "destination_id": settings["destinations"][0]["id"]},
    )
    assert response.status_code == 400
    assert "Nenhuma conta do Google" in response.json()["detail"]


# --- No Docker ---------------------------------------------------------------------


@pytest.fixture
def docker(client, monkeypatch):
    monkeypatch.setenv("INTERLINEAR_IN_CONTAINER", "1")
    return client


def test_no_docker_o_login_nao_existe(docker, aberto, google):
    status = docker.get("/api/google/status").json()
    assert status["available"] is False
    assert "Docker" in status["reason"]
    assert status["connected"] is False

    response = docker.post("/api/google/login")
    assert response.status_code == 400
    assert "Docker" in response.json()["detail"]
    assert aberto == []

    callback = docker.get("/oauth/google/callback", params={"state": "x", "code": "c"})
    assert callback.status_code == 400
    assert google.requests == []


def test_no_docker_nao_da_para_escolher_o_google(docker):
    response = docker.put(
        "/api/kindle/settings", json={"destinations": [KINDLE], "method": "google"}
    )
    assert response.status_code == 400
    assert "SMTP" in response.json()["detail"]


def test_sem_chaveiro_o_login_nao_existe(client):
    with chaveiro_falso.sem_chaveiro():
        status = client.get("/api/google/status").json()
    assert status["available"] is False
    assert "chaveiro" in status["reason"]
