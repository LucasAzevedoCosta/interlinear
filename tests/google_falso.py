"""Servidor falso do Google (OAuth e Gmail API) para os testes, via httpx.MockTransport.

As respostas saem das fixtures da Fase 0 (tests/fixtures/envio_kindle/),
derivadas da documentação: nada aqui fala com o Google de verdade.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs

import httpx

PASTA = Path(__file__).parent / "fixtures" / "envio_kindle"
TOKEN = json.loads((PASTA / "google_oauth" / "token.json").read_text("utf-8"))
GMAIL = json.loads((PASTA / "gmail" / "send.json").read_text("utf-8"))

CLIENT_ID = TOKEN["troca_do_codigo"]["pedido"]["client_id"]
EMAIL = TOKEN["id_token_payload"]["email"]
REFRESH = TOKEN["troca_do_codigo"]["resposta_ok"]["corpo"]["refresh_token"]


def gmail_error(name: str) -> tuple[int, dict]:
    caso = GMAIL["erros"][name]
    return caso["status"], caso["corpo"]


class FakeGoogle:
    """Registra os pedidos e responde conforme a configuração."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.token_response = TOKEN["troca_do_codigo"]["resposta_ok"]["corpo"]
        self.refresh_status = 200
        self.refresh_delay = 0.0
        self.revoke_offline = False
        # Respostas da Gmail API, consumidas em ordem; vazia = 200.
        self.gmail: list[tuple[int, dict] | Exception] = []
        self.lock = threading.Lock()

    def form(self, request: httpx.Request) -> dict[str, str]:
        return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}

    def of(self, url_part: str) -> list[httpx.Request]:
        return [r for r in self.requests if url_part in str(r.url)]

    def token_requests(self, grant: str) -> list[dict[str, str]]:
        forms = [self.form(r) for r in self.of("oauth2.googleapis.com/token")]
        return [f for f in forms if f.get("grant_type") == grant]

    def handler(self, request: httpx.Request) -> httpx.Response:
        with self.lock:
            self.requests.append(request)
        url = str(request.url)
        if url.startswith("https://oauth2.googleapis.com/token"):
            form = self.form(request)
            if form["grant_type"] == "authorization_code":
                return httpx.Response(200, json=self.token_response)
            if self.refresh_delay:
                time.sleep(self.refresh_delay)
            if self.refresh_status != 200:
                return httpx.Response(
                    self.refresh_status, json=TOKEN["renovacao"]["resposta_invalid_grant"]["corpo"]
                )
            return httpx.Response(200, json=TOKEN["renovacao"]["resposta_ok"]["corpo"])
        if url.startswith("https://oauth2.googleapis.com/revoke"):
            if self.revoke_offline:
                raise httpx.ConnectError("sem internet", request=request)
            return httpx.Response(200, json={})
        if url.startswith("https://gmail.googleapis.com/upload/gmail/v1/users/me/messages/send"):
            with self.lock:
                result = self.gmail.pop(0) if self.gmail else None
            if isinstance(result, Exception):
                raise result
            if result is None:
                return httpx.Response(200, json=GMAIL["resposta_ok"]["corpo"])
            status, body = result
            return httpx.Response(status, json=body)
        return httpx.Response(404, json={"error": "rota desconhecida no servidor falso"})

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
