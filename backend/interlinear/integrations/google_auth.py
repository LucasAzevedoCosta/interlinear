"""Login com Google (OAuth 2 com PKCE) e envio pela Gmail API.

O app é distribuído (.dmg, .exe, PyPI): qualquer segredo embutido nele é
público. O Google trata o cliente "app para computador" como público ("Desktop
apps are public clients and cannot keep secrets confidential"); quem garante
que quem troca o código é quem começou o login é o PKCE. O `state` impede que
alguém forje o retorno.

Escopos mínimos: `openid email` (o endereço da pessoa) e `gmail.send` (só
enviar; não lê e-mail nenhum). Na tela de consentimento a pessoa pode
desmarcar `gmail.send`, então os escopos devolvidos são conferidos.

Onde vale (decisão do usuário, 2026-12-12): só fora do Docker e com chaveiro
do sistema. O refresh token fica no chaveiro e nunca vai para o disco; o
access token, o `state` e o `code_verifier` ficam só em memória.

Envio (decisão do usuário, 2026-12-12): um caminho só, o upload simples da
Gmail API com a mensagem inteira (`message/rfc822`), até 35 MiB.

Fontes e fixtures: docs-local/envio-kindle-fase0.md e
tests/fixtures/envio_kindle/ (derivadas da documentação).
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlencode

import httpx

from . import keychain
from .mail import MailError

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
# URL, não senha: o bandit se engana com o nome.
TOKEN_URL = "https://oauth2.googleapis.com/token"  # nosec B105
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SEND_URL = "https://gmail.googleapis.com/upload/gmail/v1/users/me/messages/send?uploadType=media"

GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
SCOPES = ("openid", "email", GMAIL_SEND_SCOPE)
GOOGLE_ISSUERS = frozenset({"https://accounts.google.com", "accounts.google.com"})

# O cliente OAuth "app para computador" do Interlinear (decisão do usuário,
# 2026-12-12). Para o Google, esse tipo de cliente é público: o id e o secret
# vão dentro de qualquer app distribuído, e quem protege o login é o PKCE.
# Ficam vazios até o projeto do Google Cloud existir (checklist do teste real
# em docs-local/envio-kindle-fase0.md); vazios e sem as variáveis de ambiente
# abaixo, o login com Google fica indisponível.
GOOGLE_CLIENT_ID = ""
GOOGLE_CLIENT_SECRET = ""  # nosec B105

# As variáveis valem por cima das constantes (desenvolvimento e testes).
# Nomes, não segredos: o bandit se engana.
CLIENT_ID_ENV = "INTERLINEAR_GOOGLE_CLIENT_ID"
CLIENT_SECRET_ENV = "INTERLINEAR_GOOGLE_CLIENT_SECRET"  # nosec B105
KEYCHAIN_ITEM = "google"

CALLBACK_PATH = "/oauth/google/callback"
STATE_TTL = 600  # segundos para a pessoa terminar o login no navegador
REFRESH_MARGIN = 60  # renova o access token quando falta menos que isso

LOGIN_AGAIN = "Entre de novo com o Google nas preferências do envio ao Kindle."
MISSING_SEND_SCOPE = (
    "O Google não deu a permissão de enviar e-mail: na tela do Google, marque a caixa "
    "'Enviar e-mail em seu nome' e entre de novo."
)


class GoogleAuthError(Exception):
    """Falha no login, com mensagem para quem usa."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    client_secret: str = ""

    def __repr__(self) -> str:
        return f"OAuthClient(client_id={self.client_id!r})"


def oauth_client() -> OAuthClient | None:
    """O cliente OAuth: variável de ambiente por cima da constante, ou None.

    Se o id vem da variável, o secret também vem dela (mesmo vazio): não se
    mistura o id de um projeto com o secret de outro.
    """
    from_env = os.environ.get(CLIENT_ID_ENV, "").strip()
    if from_env:
        return OAuthClient(from_env, os.environ.get(CLIENT_SECRET_ENV, "").strip())
    if GOOGLE_CLIENT_ID.strip():
        return OAuthClient(GOOGLE_CLIENT_ID.strip(), GOOGLE_CLIENT_SECRET.strip())
    return None


def in_container() -> bool:
    return os.environ.get("INTERLINEAR_IN_CONTAINER") == "1"


def unavailable_reason() -> str:
    """Por que o login com Google não está disponível aqui, ou vazio."""
    if in_container():
        return (
            "O login com Google só existe no aplicativo instalado (Mac ou Windows). "
            "No Docker, o envio ao Kindle é pelo SMTP."
        )
    if not keychain.available():
        return (
            "O login com Google precisa do chaveiro do sistema, que não existe aqui. "
            "Use o envio pelo SMTP."
        )
    if oauth_client() is None:
        return (
            "Esta versão do Interlinear ainda não tem o login com Google configurado "
            "(falta o cliente OAuth do Google). Use o envio pelo SMTP."
        )
    return ""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def pkce_pair() -> tuple[str, str]:
    """(code_verifier, code_challenge S256). O verifier tem 64 caracteres."""
    verifier = _b64url(secrets.token_bytes(48))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def decode_id_token(id_token: str, client_id: str) -> dict[str, Any]:
    """O payload do id_token, com aud e iss conferidos.

    Sem conferir a assinatura: o token vem direto do endpoint do Google por
    HTTPS, caso em que a documentação do OpenID Connect dispensa a validação.
    """
    try:
        payload_part = id_token.split(".")[1]
        payload = json.loads(
            base64.urlsafe_b64decode(payload_part + "=" * (-len(payload_part) % 4))
        )
    except (IndexError, ValueError) as exc:
        raise GoogleAuthError("O Google devolveu uma identificação ilegível.") from exc
    if payload.get("aud") != client_id or payload.get("iss") not in GOOGLE_ISSUERS:
        raise GoogleAuthError("O Google devolveu uma identificação de outro aplicativo.")
    if not payload.get("email"):
        raise GoogleAuthError("O Google não informou o endereço de e-mail.")
    return payload


@dataclass
class _Pending:
    verifier: str
    redirect_uri: str
    created: float


class GoogleAuth:
    """O ciclo de vida do login: começar, terminar, renovar, sair."""

    def __init__(
        self,
        client: OAuthClient,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.client = client
        self._transport = transport
        self._clock = clock
        self._pending: dict[str, _Pending] = {}
        self._pending_lock = threading.Lock()
        # Uma renovação por vez: dois envios simultâneos não renovam em paralelo.
        self._token_lock = threading.Lock()
        self._access_token = ""  # nosec B105
        self._expires_at = 0.0
        self._account: dict[str, Any] | None = None
        self._account_loaded = False

    def _http(self) -> httpx.Client:
        return httpx.Client(transport=self._transport, timeout=30.0)

    # --- Login -----------------------------------------------------------------

    def start(self, redirect_uri: str) -> str:
        """A URL de login. Guarda state e verifier só em memória."""
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(24)
        now = self._clock()
        with self._pending_lock:
            self._pending = {
                key: value
                for key, value in self._pending.items()
                if now - value.created < STATE_TTL
            }
            self._pending[state] = _Pending(verifier, redirect_uri, now)
        params = {
            "client_id": self.client.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
            # Refresh token novo mesmo se a pessoa já autorizou antes.
            "prompt": "consent",
        }
        return f"{AUTH_URL}?{urlencode(params)}"

    def _take_pending(self, state: str) -> _Pending:
        """O login pendente desse state, de uso único e com prazo."""
        with self._pending_lock:
            pending = self._pending.pop(state or "", None)
        if pending is None:
            raise GoogleAuthError(
                "Este retorno do Google não corresponde a um login começado aqui (ou já "
                "foi usado). Comece o login de novo pelo Interlinear."
            )
        if self._clock() - pending.created >= STATE_TTL:
            raise GoogleAuthError("O login demorou demais. Comece de novo pelo Interlinear.")
        return pending

    def finish(self, *, state: str, code: str = "", error: str = "") -> dict[str, Any]:
        """Termina o login a partir do retorno do navegador. Devolve a conta."""
        pending = self._take_pending(state)
        if error:
            if error == "access_denied":
                raise GoogleAuthError("O login foi cancelado na tela do Google.")
            raise GoogleAuthError(f"O Google recusou o login ({error}).")
        if not code:
            raise GoogleAuthError("O Google não devolveu o código de autorização.")

        data = {
            "client_id": self.client.client_id,
            "code": code,
            "code_verifier": pending.verifier,
            "grant_type": "authorization_code",
            "redirect_uri": pending.redirect_uri,
        }
        if self.client.client_secret:
            data["client_secret"] = self.client.client_secret
        tokens = self._token_request(data)

        granted = set(str(tokens.get("scope", "")).split())
        refresh_token = tokens.get("refresh_token") or ""
        if GMAIL_SEND_SCOPE not in granted:
            # A pessoa desmarcou o envio: o token não serve, e é devolvido.
            self._revoke(refresh_token or tokens.get("access_token", ""))
            raise GoogleAuthError(MISSING_SEND_SCOPE)
        if not refresh_token:
            raise GoogleAuthError("O Google não devolveu o token de renovação. Entre de novo.")
        identity = decode_id_token(str(tokens.get("id_token", "")), self.client.client_id)

        account = {
            "refresh_token": refresh_token,
            "email": identity["email"],
            "sub": identity.get("sub", ""),
            "scope": " ".join(sorted(granted)),
        }
        keychain.set_secret(KEYCHAIN_ITEM, json.dumps(account))
        with self._token_lock:
            self._account, self._account_loaded = account, True
            self._store_access(tokens)
        return self.public_account()

    def _token_request(self, data: dict[str, str]) -> dict[str, Any]:
        try:
            with self._http() as http:
                response = http.post(TOKEN_URL, data=data)
        except httpx.HTTPError as exc:
            raise GoogleAuthError(
                f"Não deu para falar com o Google ({exc.__class__.__name__})."
            ) from exc
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code != 200:
            error = body.get("error", "") if isinstance(body, dict) else ""
            if error == "invalid_grant":
                raise _InvalidGrant()
            raise GoogleAuthError(
                f"O Google recusou o pedido de token ({error or response.status_code})."
            )
        return body

    def _store_access(self, tokens: dict[str, Any]) -> None:
        self._access_token = str(tokens.get("access_token", ""))
        try:
            lifetime = float(tokens.get("expires_in", 0))
        except (TypeError, ValueError):
            lifetime = 0.0
        self._expires_at = self._clock() + lifetime

    # --- Conta e token ---------------------------------------------------------

    def _load_account(self) -> dict[str, Any] | None:
        if not self._account_loaded:
            try:
                raw = keychain.get_secret(KEYCHAIN_ITEM)
            except keychain.SecretStoreUnavailable:
                raw = ""
            try:
                account = json.loads(raw) if raw else None
            except ValueError:
                account = None
            self._account = account if isinstance(account, dict) else None
            self._account_loaded = True
        return self._account

    def public_account(self) -> dict[str, Any] | None:
        """A conta para a tela: só o endereço."""
        with self._token_lock:
            account = self._load_account()
        return {"email": account["email"]} if account else None

    def _forget(self) -> None:
        """Esquece a conta: memória e chaveiro. Chamar com _token_lock."""
        self._account, self._account_loaded = None, True
        self._access_token, self._expires_at = "", 0.0
        try:
            keychain.delete_secret(KEYCHAIN_ITEM)
        except keychain.SecretStoreUnavailable:
            pass

    def access_token(self, *, force_refresh: bool = False) -> str:
        """Um access token válido, renovando se falta pouco (uma renovação por vez)."""
        with self._token_lock:
            account = self._load_account()
            if account is None:
                raise MailError(f"Nenhuma conta do Google conectada. {LOGIN_AGAIN}")
            fresh = self._expires_at - self._clock() > REFRESH_MARGIN
            if self._access_token and fresh and not force_refresh:
                return self._access_token
            data = {
                "client_id": self.client.client_id,
                "grant_type": "refresh_token",
                "refresh_token": account["refresh_token"],
            }
            if self.client.client_secret:
                data["client_secret"] = self.client.client_secret
            try:
                tokens = self._token_request(data)
            except _InvalidGrant as exc:
                # Revogado no painel do Google, senha trocada, ou os 7 dias do
                # modo Teste: a conta deixa de valer.
                self._forget()
                raise MailError(
                    f"O Google não aceita mais a autorização desta conta (revogada ou "
                    f"vencida). {LOGIN_AGAIN}"
                ) from exc
            except GoogleAuthError as exc:
                raise MailError(exc.message, retryable=True) from exc
            self._store_access(tokens)
            return self._access_token

    @property
    def email(self) -> str:
        account = self.public_account()
        return account["email"] if account else ""

    def logout(self) -> str:
        """Revoga no Google e apaga do chaveiro. Devolve um aviso, ou vazio."""
        with self._token_lock:
            account = self._load_account()
            token = account["refresh_token"] if account else ""
            self._forget()
        if token and not self._revoke(token):
            return (
                "A conta foi desconectada daqui, mas não deu para avisar o Google (sem "
                "internet?). Para revogar de vez, abra myaccount.google.com/permissions."
            )
        return ""

    def _revoke(self, token: str) -> bool:
        if not token:
            return True
        try:
            with self._http() as http:
                response = http.post(REVOKE_URL, data={"token": token})
        except httpx.HTTPError:
            return False
        return response.status_code == 200


class _InvalidGrant(Exception):
    """Refresh token revogado ou vencido."""


# --- Envio pela Gmail API ----------------------------------------------------------


_RETRYABLE_403 = frozenset({"userRateLimitExceeded", "rateLimitExceeded"})


def _error_reasons(response: httpx.Response) -> tuple[set[str], str]:
    try:
        error = response.json().get("error", {})
    except (ValueError, AttributeError):
        return set(), ""
    if not isinstance(error, dict):
        return set(), ""
    reasons = {str(e.get("reason", "")) for e in error.get("errors") or [] if isinstance(e, dict)}
    reasons |= {str(d.get("reason", "")) for d in error.get("details") or [] if isinstance(d, dict)}
    return reasons - {""}, str(error.get("message", ""))


class GmailSender:
    """Entrega pela Gmail API: upload simples da mensagem inteira."""

    def __init__(self, auth: GoogleAuth, *, transport: httpx.BaseTransport | None = None) -> None:
        self.auth = auth
        self._transport = transport

    def send(self, message: EmailMessage) -> None:
        body = message.as_bytes(policy=policy.SMTP)
        response = self._post(body, self.auth.access_token())
        if response.status_code == 401:
            # Token recusado: renova uma vez e tenta de novo (nada foi aceito).
            response = self._post(body, self.auth.access_token(force_refresh=True))
        self._check(response)

    def _post(self, body: bytes, token: str) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "message/rfc822"}
        try:
            with httpx.Client(transport=self._transport, timeout=120.0) as http:
                return http.post(SEND_URL, content=body, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise MailError(
                f"Não deu para conectar ao Gmail ({exc.__class__.__name__}).", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            # A mensagem pode ter saído: na dúvida, não repete.
            raise MailError(
                "A conexão com o Gmail caiu durante o envio. Não dá para saber se a "
                "mensagem saiu: confira a pasta de enviados do Gmail antes de mandar de novo."
            ) from exc

    def _check(self, response: httpx.Response) -> None:
        status = response.status_code
        if status == 200:
            return
        reasons, detail = _error_reasons(response)
        if status == 401:
            raise MailError(f"O Gmail recusou a autorização desta conta. {LOGIN_AGAIN}")
        if status == 403:
            if reasons & {"insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}:
                raise MailError(MISSING_SEND_SCOPE)
            if "dailyLimitExceeded" in reasons:
                raise MailError("O limite diário do Gmail foi atingido. Tente amanhã.")
            if "domainPolicy" in reasons:
                raise MailError(
                    "O administrador desta conta do Google desligou o acesso de aplicativos "
                    "ao Gmail. Use outra conta ou o SMTP."
                )
            if reasons & _RETRYABLE_403:
                raise MailError("O Gmail pediu para esperar (limite de uso).", retryable=True)
            raise MailError(f"O Gmail recusou o envio (403: {detail or 'sem detalhe'}).")
        if status == 429:
            raise MailError(
                "O Gmail limitou os envios desta conta por enquanto (pode levar horas).",
                retryable=True,
            )
        if status >= 500:
            raise MailError(f"O Gmail está com problema ({status}).", retryable=True)
        raise MailError(f"O Gmail recusou a mensagem ({status}: {detail or 'sem detalhe'}).")


# --- Instância do app --------------------------------------------------------------

_auth: GoogleAuth | None = None
_auth_lock = threading.Lock()
# Os testes trocam pelo servidor falso (httpx.MockTransport); no app é None.
transport: httpx.BaseTransport | None = None


def get_auth() -> GoogleAuth | None:
    """O GoogleAuth do app, se houver cliente OAuth configurado."""
    global _auth
    client = oauth_client()
    if client is None:
        return None
    with _auth_lock:
        if _auth is None or _auth.client != client:
            _auth = GoogleAuth(client, transport=transport)
        return _auth


def gmail_sender(auth: GoogleAuth) -> GmailSender:
    return GmailSender(auth, transport=transport)


def reset() -> None:
    """Para os testes."""
    global _auth
    with _auth_lock:
        _auth = None
