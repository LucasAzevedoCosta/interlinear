"""Fixtures do envio ao Kindle (Fase 0): coerência interna.

As fixtures em tests/fixtures/envio_kindle/ foram montadas a partir da
documentação oficial, sem chamar API nenhuma. Estes testes não provam que o
Google ou a Amazon respondem assim; conferem só que as fixtures estão marcadas
como derivadas e que os exemplos batem entre si (o id_token decodifica no
payload anunciado, o code_challenge é o SHA-256 do code_verifier etc.), para
que as fases seguintes possam confiar nelas até o teste real substituí-las.
"""

from __future__ import annotations

import base64
import hashlib
import json
from email import message_from_bytes
from pathlib import Path

import pytest

PASTA = Path(__file__).parent / "fixtures" / "envio_kindle"
ARQUIVOS = sorted(PASTA.rglob("*.json"))


def _carregar(relativo: str) -> dict:
    return json.loads((PASTA / relativo).read_text(encoding="utf-8"))


def _b64url_decode(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def test_ha_fixtures():
    assert len(ARQUIVOS) >= 5


@pytest.mark.parametrize("arquivo", ARQUIVOS, ids=lambda p: str(p.relative_to(PASTA)))
def test_toda_fixture_diz_que_e_derivada(arquivo):
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    assert dados["_origem"].startswith("Derivado da documentação, não resposta real")


def test_code_challenge_e_o_sha256_do_verifier():
    autorizacao = _carregar("google_oauth/autorizacao.json")["parametros_obrigatorios"]
    verifier = _carregar("google_oauth/token.json")["troca_do_codigo"]["pedido"]["code_verifier"]
    esperado = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    assert autorizacao["code_challenge"] == esperado.decode()
    assert autorizacao["code_challenge_method"] == "S256"
    assert 43 <= len(verifier) <= 128


def test_id_token_decodifica_no_payload_anunciado():
    token = _carregar("google_oauth/token.json")
    for caso in ("resposta_ok", "resposta_ok_sem_gmail_send"):
        id_token = token["troca_do_codigo"][caso]["corpo"]["id_token"]
        _, payload, _ = id_token.split(".")
        assert json.loads(_b64url_decode(payload)) == token["id_token_payload"]


def test_escopos_concedidos_com_e_sem_gmail_send():
    troca = _carregar("google_oauth/token.json")["troca_do_codigo"]
    gmail_send = "https://www.googleapis.com/auth/gmail.send"
    assert gmail_send in troca["resposta_ok"]["corpo"]["scope"].split()
    assert gmail_send not in troca["resposta_ok_sem_gmail_send"]["corpo"]["scope"].split()


def test_mensagem_raw_volta_igual_em_base64url():
    texto = _carregar("gmail/send.json")["pedido_raw"]["mensagem_rfc2822"].encode()
    raw = base64.urlsafe_b64encode(texto).decode()
    mensagem = message_from_bytes(_b64url_decode(raw))
    assert mensagem["To"].endswith("@kindle.com")


def test_limites_de_tamanho():
    metodo = _carregar("gmail/send.json")["metodo"]
    assert int(metodo["mediaUpload"]["maxSize"]) == 35 * 1024 * 1024
    assert "https://www.googleapis.com/auth/gmail.send" in metodo["scopes"]
    assert _carregar("amazon/send_to_kindle.json")["limites_email"]["tamanho_total_mb"] == 50


def test_outlook_sem_smtp_com_senha():
    provedores = _carregar("smtp/provedores.json")["provedores"]
    assert provedores["outlook"]["senha"] is None
    assert all(not p["senha_comum_aceita"] for p in provedores.values())
