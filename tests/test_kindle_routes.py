"""Rotas do envio ao Kindle (routes/kindle.py), com SMTP falso e sem chaveiro real."""

from __future__ import annotations

import json
import smtplib
import sys
import time
from pathlib import Path

import chaveiro_falso
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from interlinear.core.blocks import Block, Chapter, Document  # noqa: E402
from interlinear.core.epub_check import Problem  # noqa: E402
from interlinear.deps import get_store, reset_caches  # noqa: E402
from interlinear.integrations import mail  # noqa: E402
from interlinear.routes import kindle as kindle_routes  # noqa: E402

SENHA = "senha-de-app-secreta"
KINDLE = {"label": "Kindle da sala", "address": "leitora_abc@kindle.com"}
SMTP = {"preset": "yahoo", "username": "eu@yahoo.com"}


class FakeSMTP:
    """Servidor SMTP de mentira, com registro de tudo o que aconteceu."""

    connections: list[FakeSMTP] = []
    send_error: Exception | None = None

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port = host, port
        self.events: list[str] = []
        self.sent: list = []
        FakeSMTP.connections.append(self)

    def ehlo(self):
        self.events.append("ehlo")

    def has_extn(self, name):
        return True

    def starttls(self, context=None):
        self.events.append("starttls")

    def login(self, user, password):
        self.events.append(f"login:{user}:{password == SENHA}")

    def send_message(self, message):
        self.events.append("send")
        if FakeSMTP.send_error is not None:
            raise FakeSMTP.send_error
        self.sent.append(message)
        return {}

    def quit(self):
        self.events.append("quit")

    def close(self):
        self.events.append("close")


class FakeSender(mail.SmtpSender):
    def __init__(self, config, **kwargs):
        super().__init__(config, smtp_factory=FakeSMTP, smtp_ssl_factory=FakeSMTP)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("INTERLINEAR_SMTP_PASSWORD", raising=False)
    monkeypatch.setattr(kindle_routes, "SmtpSender", FakeSender)
    monkeypatch.setattr(FakeSMTP, "connections", [])
    monkeypatch.setattr(FakeSMTP, "send_error", None)
    reset_caches()
    from interlinear.main import app

    with chaveiro_falso.sem_chaveiro(), TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client
    reset_caches()


@pytest.fixture
def com_senha(monkeypatch):
    monkeypatch.setenv("INTERLINEAR_SMTP_PASSWORD", SENHA)


def _settings_file(tmp_path: Path) -> str:
    return (tmp_path / "settings.json").read_text("utf-8")


def _configure(client, **extra) -> dict:
    payload = {"destinations": [KINDLE], "smtp": SMTP, **extra}
    response = client.put("/api/kindle/settings", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["kindle"]


def _project(images: dict[str, bytes] | None = None) -> str:
    document = Document(
        title="Alice no País das Maravilhas",
        chapters=[
            Chapter(
                title="Um",
                blocks=[Block(kind="paragraph", text="Down.", translated="Para baixo.")],
            )
        ],
    )
    if images:
        document.images.update(images)
    return get_store().create(document, source_kind="epub", source_filename="a.epub").id


def _wait(client, job_id: str) -> dict:
    deadline = time.time() + 10
    while time.time() < deadline:
        job = client.get(f"/api/kindle/jobs/{job_id}").json()["job"]
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError("o envio não terminou")


# --- Preferências ------------------------------------------------------------------


def test_preferencias_padrao(client):
    data = client.get("/api/kindle/settings").json()["kindle"]
    assert data["destinations"] == []
    assert data["method"] == "smtp"
    assert data["password"]["source"] == ""
    assert data["password"]["env"] == "INTERLINEAR_SMTP_PASSWORD"
    assert data["keychain_available"] is False
    assert set(data["presets"]) == {"gmail", "icloud", "yahoo", "other"}


def test_preset_preenche_servidor_e_porta(client, tmp_path):
    data = _configure(client)
    assert data["smtp"] == {
        "preset": "yahoo",
        "host": "smtp.mail.yahoo.com",
        "port": 465,
        "security": "ssl",
        "username": "eu@yahoo.com",
    }
    assert data["destinations"][0]["label"] == "Kindle da sala"
    assert data["destinations"][0]["id"]
    saved = json.loads(_settings_file(tmp_path))["kindle"]
    assert saved["smtp"]["host"] == "smtp.mail.yahoo.com"


def test_lista_de_kindles_com_nome(client):
    data = _configure(
        client,
        destinations=[KINDLE, {"label": "App do celular", "address": "leitora_app@kindle.com"}],
    )
    assert [d["label"] for d in data["destinations"]] == ["Kindle da sala", "App do celular"]


def test_preset_gmail(client):
    data = _configure(client, smtp={"preset": "gmail", "username": "eu@gmail.com"})
    assert (data["smtp"]["host"], data["smtp"]["port"], data["smtp"]["security"]) == (
        "smtp.gmail.com",
        465,
        "ssl",
    )


@pytest.mark.parametrize(
    "payload, trecho",
    [
        ({"destinations": [{"label": "X", "address": "eu@gmail.com"}]}, "@kindle.com"),
        ({"destinations": [{"label": "", "address": "a@kindle.com"}]}, "nome"),
        ({"destinations": [KINDLE, KINDLE]}, "duas vezes"),
        ({"smtp": {"preset": "other", "host": "smtp-mail.outlook.com"}}, "Microsoft"),
        ({"smtp": {"preset": "other", "host": "x.com", "security": "none"}}, "TLS"),
        ({"smtp": {"preset": "outlook"}}, "Provedor desconhecido"),
        ({"smtp": {"preset": "other", "host": "x.com", "port": "abc"}}, "número"),
    ],
)
def test_preferencias_invalidas(client, payload, trecho):
    response = client.put("/api/kindle/settings", json=payload)
    assert response.status_code == 400
    assert trecho in response.json()["detail"]


def test_senha_sem_chaveiro_e_recusada_e_nada_vai_para_o_disco(client, tmp_path):
    response = client.put(
        "/api/kindle/settings", json={"destinations": [KINDLE], "smtp": SMTP, "password": SENHA}
    )
    assert response.status_code == 400
    assert "INTERLINEAR_SMTP_PASSWORD" in response.json()["detail"]
    assert not (tmp_path / "settings.json").exists()


def test_senha_vai_para_o_chaveiro_e_nunca_para_o_settings(client, tmp_path):
    with chaveiro_falso.usar() as backend:
        data = _configure(client, password=SENHA)
        assert backend.items == {("Interlinear", "smtp"): SENHA}
        assert data["password"]["source"] == "keychain"
        assert data["keychain_available"] is True
        assert SENHA not in _settings_file(tmp_path)
        assert SENHA not in client.get("/api/kindle/settings").text
        assert SENHA not in client.get("/api/settings").text

        # Sem "password", mantém; com "", apaga.
        _configure(client)
        assert backend.items
        _configure(client, password="")
        assert backend.items == {}


def test_senha_da_variavel_de_ambiente(client, com_senha):
    assert client.get("/api/kindle/settings").json()["kindle"]["password"]["source"] == "env"
    assert SENHA not in client.get("/api/kindle/settings").text


def test_preferencias_gerais_nao_apagam_as_do_kindle(client, tmp_path):
    _configure(client)
    client.put("/api/settings", json={"style_notes": "formal"}).raise_for_status()
    assert json.loads(_settings_file(tmp_path))["kindle"]["destinations"][0]["label"]


# --- Teste do SMTP -----------------------------------------------------------------


def test_teste_sem_senha_explica_a_variavel(client):
    _configure(client)
    response = client.post("/api/kindle/test")
    assert response.status_code == 400
    assert "INTERLINEAR_SMTP_PASSWORD" in response.json()["detail"]
    assert FakeSMTP.connections == []


def test_teste_so_autentica_sem_enviar(client, com_senha):
    _configure(client)
    response = client.post("/api/kindle/test")
    assert response.status_code == 200, response.text
    (server,) = FakeSMTP.connections
    assert "login:eu@yahoo.com:True" in server.events
    assert "send" not in server.events


def test_teste_sem_smtp_configurado(client, com_senha):
    response = client.post("/api/kindle/test")
    assert response.status_code == 400
    assert "Configure o SMTP" in response.json()["detail"]


# --- Envio -------------------------------------------------------------------------


def test_envio_completo_grava_o_historico(client, com_senha):
    settings = _configure(client)
    project_id = _project()
    destination_id = settings["destinations"][0]["id"]

    response = client.post(
        f"/api/projects/{project_id}/send-to-kindle",
        json={"layout": "paragraph", "destination_id": destination_id},
    )
    assert response.status_code == 200, response.text
    job = _wait(client, response.json()["job"]["id"])
    assert job["status"] == "done", job
    assert "a Amazon avisa" in job["note"]
    assert job["problems"] == []

    (server,) = FakeSMTP.connections
    (message,) = server.sent
    assert message["To"] == "leitora_abc@kindle.com"
    assert message["From"] == "eu@yahoo.com"
    assert message["Subject"] == "Alice no País das Maravilhas"
    (attachment,) = message.iter_attachments()
    assert attachment.get_filename() == "Alice no País das Maravilhas (bilíngue).epub"

    history = json.loads(
        (get_store().project_dir(project_id) / "kindle-envios.json").read_text("utf-8")
    )
    (entry,) = history["sends"]
    assert entry["to"]["address"] == "leitora_abc@kindle.com"
    assert entry["from"] == "eu@yahoo.com"
    assert entry["layout"] == "paragraph"
    assert entry["size_bytes"] == job["size_bytes"] > 0
    assert entry["at"]
    assert SENHA not in json.dumps(history)

    via_rota = client.get(f"/api/projects/{project_id}/kindle-history")
    assert via_rota.status_code == 200
    assert via_rota.json() == {"sends": history["sends"]}


def test_erro_na_checagem_bloqueia_o_envio(client, com_senha, monkeypatch):
    settings = _configure(client)
    project_id = _project()
    erro = Problem("xhtml", "erro", "XHTML malformado", "OEBPS/text/ch0001.xhtml")
    monkeypatch.setattr(kindle_routes, "check_epub", lambda path, **kwargs: [erro])

    response = client.post(
        f"/api/projects/{project_id}/send-to-kindle",
        json={"layout": "translated", "destination_id": settings["destinations"][0]["id"]},
    )
    job = _wait(client, response.json()["job"]["id"])
    assert job["status"] == "error"
    assert "Nada foi enviado" in job["error"]
    assert job["problems"] == [erro.to_dict()]
    assert FakeSMTP.connections == []
    assert not (get_store().project_dir(project_id) / "kindle-envios.json").exists()


def test_aviso_na_checagem_nao_bloqueia(client, com_senha, monkeypatch):
    settings = _configure(client)
    aviso = Problem("imagem", "aviso", "tipo estranho", "OEBPS/images/x.png")
    monkeypatch.setattr(kindle_routes, "check_epub", lambda path, **kwargs: [aviso])
    response = client.post(
        f"/api/projects/{_project()}/send-to-kindle",
        json={"layout": "translated", "destination_id": settings["destinations"][0]["id"]},
    )
    job = _wait(client, response.json()["job"]["id"])
    assert job["status"] == "done"
    assert job["problems"] == [aviso.to_dict()]


@pytest.mark.parametrize(
    "smtp, limite",
    [
        ({"preset": "gmail", "username": "eu@gmail.com"}, 25_000_000),
        ({"preset": "yahoo", "username": "eu@yahoo.com"}, 50_000_000),
    ],
)
def test_limite_de_tamanho_pela_forma_de_envio(client, com_senha, monkeypatch, smtp, limite):
    settings = _configure(client, smtp=smtp)
    limites: list = []
    monkeypatch.setattr(
        kindle_routes,
        "check_epub",
        lambda path, max_bytes=None: limites.append(max_bytes) or [],
    )
    response = client.post(
        f"/api/projects/{_project()}/send-to-kindle",
        json={"layout": "translated", "destination_id": settings["destinations"][0]["id"]},
    )
    _wait(client, response.json()["job"]["id"])
    assert limites == [limite]


def test_queda_no_meio_do_envio_nao_reenvia(client, com_senha):
    settings = _configure(client)
    project_id = _project()
    FakeSMTP.send_error = smtplib.SMTPServerDisconnected("caiu")
    response = client.post(
        f"/api/projects/{project_id}/send-to-kindle",
        json={"layout": "translated", "destination_id": settings["destinations"][0]["id"]},
    )
    job = _wait(client, response.json()["job"]["id"])
    assert job["status"] == "error"
    assert "enviados" in job["error"]
    assert len(FakeSMTP.connections) == 1
    assert not (get_store().project_dir(project_id) / "kindle-envios.json").exists()


def test_recusa_temporaria_tenta_de_novo(client, com_senha, monkeypatch):
    settings = _configure(client)
    monkeypatch.setattr(mail.time, "sleep", lambda _: None)
    FakeSMTP.send_error = smtplib.SMTPDataError(451, b"try later")
    response = client.post(
        f"/api/projects/{_project()}/send-to-kindle",
        json={"layout": "translated", "destination_id": settings["destinations"][0]["id"]},
    )
    job = _wait(client, response.json()["job"]["id"])
    assert job["status"] == "error"
    assert len(FakeSMTP.connections) == 3


def test_envio_invalido(client, com_senha):
    settings = _configure(client)
    destination_id = settings["destinations"][0]["id"]
    project_id = _project()
    url = f"/api/projects/{project_id}/send-to-kindle"

    response = client.post(url, json={"layout": "x", "destination_id": destination_id})
    assert response.status_code == 400
    response = client.post(url, json={"layout": "translated", "destination_id": "nao-existe"})
    assert response.status_code == 400
    assert "Kindles cadastrados" in response.json()["detail"]
    response = client.post(
        "/api/projects/nao-existe/send-to-kindle",
        json={"layout": "translated", "destination_id": destination_id},
    )
    assert response.status_code == 404
    assert FakeSMTP.connections == []


def test_envio_sem_senha_nem_comeca(client):
    settings = _configure(client)
    response = client.post(
        f"/api/projects/{_project()}/send-to-kindle",
        json={"layout": "translated", "destination_id": settings["destinations"][0]["id"]},
    )
    assert response.status_code == 400
    assert "INTERLINEAR_SMTP_PASSWORD" in response.json()["detail"]


def test_tarefa_inexistente(client):
    assert client.get("/api/kindle/jobs/nao-existe").status_code == 404


# --- Histórico e textos da tela ----------------------------------------------------


def test_historico_de_projeto_inexistente(client):
    assert client.get("/api/projects/nao-existe/kindle-history").status_code == 404


def test_historico_vazio(client):
    project_id = _project()
    response = client.get(f"/api/projects/{project_id}/kindle-history")
    assert response.status_code == 200
    assert response.json() == {"sends": []}


def test_preferencias_trazem_os_textos_da_tela(client, com_senha, monkeypatch):
    # Com a variável de ambiente, não há mensagem de "falta senha".
    data = client.get("/api/kindle/settings").json()["kindle"]
    assert data["password"]["message"] == ""
    aviso = data["host_warnings"]["smtp-mail.outlook.com"]
    assert "A Microsoft não aceita mais senha" in aviso

    # Sem chaveiro e sem variável, a mensagem diz o que fazer.
    monkeypatch.delenv("INTERLINEAR_SMTP_PASSWORD")
    data = client.put("/api/kindle/settings", json={"destinations": [KINDLE], "smtp": SMTP}).json()[
        "kindle"
    ]
    assert "INTERLINEAR_SMTP_PASSWORD" in data["password"]["message"]
