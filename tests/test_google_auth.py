"""Login com Google e envio pela Gmail API (integrations/google_auth.py).

Tudo contra o servidor falso de tests/google_falso.py, com as respostas das
fixtures derivadas da documentação, e o chaveiro em memória.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import threading
from email import message_from_bytes, policy
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import chaveiro_falso
import httpx
import pytest
from google_falso import CLIENT_ID, EMAIL, REFRESH, TOKEN, FakeGoogle, gmail_error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from interlinear.integrations import google_auth  # noqa: E402
from interlinear.integrations.google_auth import (  # noqa: E402
    GMAIL_SEND_SCOPE,
    GmailSender,
    GoogleAuth,
    GoogleAuthError,
    OAuthClient,
    pkce_pair,
)
from interlinear.integrations.mail import MailError, build_message, deliver  # noqa: E402

REDIRECT = "http://127.0.0.1:8000/oauth/google/callback"


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def chaveiro():
    with chaveiro_falso.usar() as backend:
        yield backend


@pytest.fixture
def google():
    return FakeGoogle()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def auth(google, clock, chaveiro):
    return GoogleAuth(OAuthClient(CLIENT_ID), transport=google.transport, clock=clock)


def _state(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def _login(auth: GoogleAuth) -> dict:
    params = _state(auth.start(REDIRECT))
    return auth.finish(state=params["state"], code="4/0Acodigo")


@pytest.fixture
def epub(tmp_path) -> Path:
    path = tmp_path / "Alice (traduzido).epub"
    path.write_bytes(b"PK\x03\x04epub-falso")
    return path


def _message(epub: Path):
    return build_message(
        sender=EMAIL,
        to="leitora_abc@kindle.com",
        subject="Alice",
        epub_path=epub,
        filename=epub.name,
    )


# --- URL de login e PKCE -----------------------------------------------------------


def test_pkce():
    verifier, challenge = pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    assert challenge == expected.decode()
    assert pkce_pair()[0] != verifier


def test_url_de_login(auth):
    url = auth.start(REDIRECT)
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    params = _state(url)
    assert params["client_id"] == CLIENT_ID
    assert params["redirect_uri"] == REDIRECT
    assert params["response_type"] == "code"
    assert params["scope"] == f"openid email {GMAIL_SEND_SCOPE}"
    assert params["code_challenge_method"] == "S256"
    assert params["prompt"] == "consent"
    assert len(params["state"]) >= 32
    assert "access_type" not in params  # app instalado sempre recebe refresh token
    pending = auth._pending[params["state"]]
    digest = hashlib.sha256(pending.verifier.encode()).digest()
    assert params["code_challenge"] == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


# --- Fim do login ------------------------------------------------------------------


def test_login_completo(auth, google, chaveiro):
    params = _state(auth.start(REDIRECT))
    account = auth.finish(state=params["state"], code="4/0Acodigo")
    assert account == {"email": EMAIL}

    (form,) = google.token_requests("authorization_code")
    assert form["code"] == "4/0Acodigo"
    assert form["code_verifier"] == auth_verifier_sent(form)
    assert form["redirect_uri"] == REDIRECT
    assert "client_secret" not in form

    stored = json.loads(chaveiro.items[("Interlinear", "google")])
    assert stored["refresh_token"] == REFRESH
    assert stored["email"] == EMAIL
    assert GMAIL_SEND_SCOPE in stored["scope"]


def auth_verifier_sent(form: dict[str, str]) -> str:
    # O verifier não fica guardado depois do uso; confere só o formato.
    assert 43 <= len(form["code_verifier"]) <= 128
    return form["code_verifier"]


def test_client_secret_vai_quando_configurado(google, clock, chaveiro):
    auth = GoogleAuth(
        OAuthClient(CLIENT_ID, "segredo-publico"), transport=google.transport, clock=clock
    )
    _login(auth)
    assert google.token_requests("authorization_code")[0]["client_secret"] == "segredo-publico"


def test_state_e_de_uso_unico(auth):
    params = _state(auth.start(REDIRECT))
    auth.finish(state=params["state"], code="4/0Acodigo")
    with pytest.raises(GoogleAuthError, match="não corresponde"):
        auth.finish(state=params["state"], code="4/0Acodigo")


@pytest.mark.parametrize("state", ["", "outro-valor"])
def test_state_ausente_ou_errado(auth, google, state):
    auth.start(REDIRECT)
    with pytest.raises(GoogleAuthError, match="não corresponde"):
        auth.finish(state=state, code="4/0Acodigo")
    assert google.requests == []


def test_state_vencido(auth, clock, google):
    params = _state(auth.start(REDIRECT))
    clock.now += google_auth.STATE_TTL + 1
    with pytest.raises(GoogleAuthError, match="demorou"):
        auth.finish(state=params["state"], code="4/0Acodigo")
    assert google.requests == []


def test_login_cancelado(auth):
    params = _state(auth.start(REDIRECT))
    with pytest.raises(GoogleAuthError, match="cancelado"):
        auth.finish(state=params["state"], error="access_denied")


def test_sem_gmail_send_nao_guarda_e_devolve_o_token(auth, google, chaveiro):
    google.token_response = TOKEN["troca_do_codigo"]["resposta_ok_sem_gmail_send"]["corpo"]
    with pytest.raises(GoogleAuthError, match="Enviar e-mail em seu nome"):
        _login(auth)
    assert chaveiro.items == {}
    assert len(google.of("oauth2.googleapis.com/revoke")) == 1
    assert auth.public_account() is None


def test_id_token_de_outro_app(google, clock, chaveiro):
    auth = GoogleAuth(OAuthClient("outro-cliente"), transport=google.transport, clock=clock)
    with pytest.raises(GoogleAuthError, match="outro aplicativo"):
        _login(auth)
    assert chaveiro.items == {}


# --- Access token --------------------------------------------------------------------


def test_access_token_reaproveita_e_renova_perto_de_vencer(auth, google, clock):
    _login(auth)
    first = auth.access_token()
    assert google.token_requests("refresh_token") == []
    clock.now += 3599 - google_auth.REFRESH_MARGIN + 1
    renewed = auth.access_token()
    assert renewed != first
    (form,) = google.token_requests("refresh_token")
    assert form["refresh_token"] == REFRESH


def test_renovacao_unica_com_envios_simultaneos(auth, google, clock):
    _login(auth)
    clock.now += 10_000
    google.refresh_delay = 0.05
    results: list[str] = []
    threads = [
        threading.Thread(target=lambda: results.append(auth.access_token())) for _ in range(5)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(google.token_requests("refresh_token")) == 1
    assert len(set(results)) == 1


def test_conta_lida_do_chaveiro_depois_de_reabrir(auth, google, clock, chaveiro):
    _login(auth)
    reopened = GoogleAuth(OAuthClient(CLIENT_ID), transport=google.transport, clock=clock)
    assert reopened.public_account() == {"email": EMAIL}
    reopened.access_token()  # sem access token em memória: renova
    assert len(google.token_requests("refresh_token")) == 1


def test_invalid_grant_desconecta(auth, google, clock, chaveiro):
    _login(auth)
    clock.now += 10_000
    google.refresh_status = 400
    with pytest.raises(MailError, match="Entre de novo"):
        auth.access_token()
    assert chaveiro.items == {}
    assert auth.public_account() is None


def test_sem_conta(auth):
    with pytest.raises(MailError, match="Nenhuma conta"):
        auth.access_token()


# --- Sair ----------------------------------------------------------------------------


def test_sair_revoga_e_apaga(auth, google, chaveiro):
    _login(auth)
    assert auth.logout() == ""
    (revoke,) = google.of("oauth2.googleapis.com/revoke")
    assert google.form(revoke)["token"] == REFRESH
    assert chaveiro.items == {}
    assert auth.public_account() is None


def test_sair_sem_internet_apaga_mesmo_assim(auth, google, chaveiro):
    _login(auth)
    google.revoke_offline = True
    warning = auth.logout()
    assert "myaccount.google.com/permissions" in warning
    assert chaveiro.items == {}


# --- Gmail API -----------------------------------------------------------------------


@pytest.fixture
def gmail(auth, google):
    _login(auth)
    return GmailSender(auth, transport=google.transport)


def test_envio_pelo_upload_simples(gmail, google, epub):
    gmail.send(_message(epub))
    (request,) = google.of("gmail.googleapis.com")
    assert str(request.url).endswith("/upload/gmail/v1/users/me/messages/send?uploadType=media")
    assert request.headers["Content-Type"] == "message/rfc822"
    assert request.headers["Authorization"].startswith("Bearer ya29.")
    parsed = message_from_bytes(request.content, policy=policy.default)
    assert parsed["To"] == "leitora_abc@kindle.com"
    (attachment,) = parsed.iter_attachments()
    assert attachment.get_content_type() == "application/epub+zip"


def test_401_renova_uma_vez_e_tenta_de_novo(gmail, google, epub):
    google.gmail = [gmail_error("401_credencial_invalida")]
    gmail.send(_message(epub))
    assert len(google.of("gmail.googleapis.com")) == 2
    assert len(google.token_requests("refresh_token")) == 1


def test_401_duas_vezes_pede_login(gmail, google, epub):
    google.gmail = [gmail_error("401_credencial_invalida")] * 2
    with pytest.raises(MailError, match="Entre de novo") as caught:
        gmail.send(_message(epub))
    assert not caught.value.retryable


@pytest.mark.parametrize(
    "erro, retryable, trecho",
    [
        ("403_escopo_insuficiente", False, "Enviar e-mail em seu nome"),
        ("403_limite_diario", False, "limite diário"),
        ("403_politica_do_dominio", False, "administrador"),
        ("403_limite_por_usuario", True, "esperar"),
        ("403_limite_do_projeto", True, "esperar"),
        ("429_limite_de_envio", True, "limitou"),
        ("500_erro_interno", True, "problema"),
    ],
)
def test_erros_da_gmail(gmail, google, epub, erro, retryable, trecho):
    google.gmail = [gmail_error(erro)]
    with pytest.raises(MailError) as caught:
        gmail.send(_message(epub))
    assert caught.value.retryable is retryable
    assert trecho in caught.value.message


def test_falha_de_conexao_antes_de_enviar_pode_ser_repetida(gmail, google, epub):
    google.gmail = [httpx.ConnectError("sem rede")]
    with pytest.raises(MailError) as caught:
        gmail.send(_message(epub))
    assert caught.value.retryable


def test_queda_no_meio_nao_e_repetida(gmail, google, epub):
    google.gmail = [httpx.ReadTimeout("caiu")]
    with pytest.raises(MailError) as caught:
        gmail.send(_message(epub))
    assert not caught.value.retryable
    assert "enviados" in caught.value.message


def test_deliver_repete_5xx_e_para_no_aceito(gmail, google, epub):
    google.gmail = [gmail_error("500_erro_interno"), gmail_error("500_erro_interno")]
    deliver(gmail, _message(epub), sleep=lambda _: None)
    assert len(google.of("gmail.googleapis.com")) == 3


def test_deliver_nunca_reenvia_o_aceito(gmail, google, epub):
    deliver(gmail, _message(epub), sleep=lambda _: None)
    assert len(google.of("gmail.googleapis.com")) == 1


# --- Disponibilidade ---------------------------------------------------------------


def test_indisponivel_no_docker(monkeypatch, chaveiro):
    monkeypatch.setenv("INTERLINEAR_IN_CONTAINER", "1")
    monkeypatch.setenv("INTERLINEAR_GOOGLE_CLIENT_ID", CLIENT_ID)
    assert "Docker" in google_auth.unavailable_reason()


def test_indisponivel_sem_chaveiro(monkeypatch):
    monkeypatch.delenv("INTERLINEAR_IN_CONTAINER", raising=False)
    monkeypatch.setenv("INTERLINEAR_GOOGLE_CLIENT_ID", CLIENT_ID)
    with chaveiro_falso.sem_chaveiro():
        assert "chaveiro" in google_auth.unavailable_reason()


def test_indisponivel_sem_cliente_oauth(monkeypatch, chaveiro):
    monkeypatch.delenv("INTERLINEAR_IN_CONTAINER", raising=False)
    monkeypatch.delenv("INTERLINEAR_GOOGLE_CLIENT_ID", raising=False)
    assert "cliente OAuth" in google_auth.unavailable_reason()


def test_disponivel_fora_do_docker_com_chaveiro_e_cliente(monkeypatch, chaveiro):
    monkeypatch.delenv("INTERLINEAR_IN_CONTAINER", raising=False)
    monkeypatch.setenv("INTERLINEAR_GOOGLE_CLIENT_ID", CLIENT_ID)
    assert google_auth.unavailable_reason() == ""


def test_constantes_vazias_no_codigo():
    # Até o projeto do Google Cloud existir (checklist da Fase 0).
    assert google_auth.GOOGLE_CLIENT_ID == ""
    assert google_auth.GOOGLE_CLIENT_SECRET == ""


def test_cliente_das_constantes(monkeypatch):
    monkeypatch.delenv("INTERLINEAR_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("INTERLINEAR_GOOGLE_CLIENT_SECRET", raising=False)
    assert google_auth.oauth_client() is None
    monkeypatch.setattr(google_auth, "GOOGLE_CLIENT_ID", "id-do-app.apps.googleusercontent.com")
    monkeypatch.setattr(google_auth, "GOOGLE_CLIENT_SECRET", "secret-do-app")
    assert google_auth.oauth_client() == OAuthClient(
        "id-do-app.apps.googleusercontent.com", "secret-do-app"
    )


def test_variavel_vale_por_cima_das_constantes(monkeypatch):
    monkeypatch.setattr(google_auth, "GOOGLE_CLIENT_ID", "id-do-app")
    monkeypatch.setattr(google_auth, "GOOGLE_CLIENT_SECRET", "secret-do-app")
    monkeypatch.setenv("INTERLINEAR_GOOGLE_CLIENT_ID", "id-de-teste")
    monkeypatch.delenv("INTERLINEAR_GOOGLE_CLIENT_SECRET", raising=False)
    # O secret do app não vai junto com o id de outro projeto.
    assert google_auth.oauth_client() == OAuthClient("id-de-teste", "")
    monkeypatch.setenv("INTERLINEAR_GOOGLE_CLIENT_SECRET", "secret-de-teste")
    assert google_auth.oauth_client() == OAuthClient("id-de-teste", "secret-de-teste")


def test_segredo_do_cliente_fora_do_repr():
    assert "segredo" not in repr(OAuthClient(CLIENT_ID, "segredo"))
