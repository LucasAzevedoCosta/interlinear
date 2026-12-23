"""Rotas do login com Google: estado, entrar, retorno do navegador e sair.

O login só existe no aplicativo instalado, com chaveiro (decisão do usuário,
2026-12-12). No Docker, ou sem chaveiro, `GET /api/google/status` diz por quê
e as outras rotas recusam com a mesma explicação.

O retorno do Google chega por GET em /oauth/google/callback, vindo do
navegador. A proteção de Host e Origin da `main.local_only` vale para ele sem
exceção: o Host é 127.0.0.1:<porta> e GET não tem o Origin conferido.
"""

from __future__ import annotations

import asyncio
import html
import logging
import webbrowser
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from ..integrations import google_auth
from ..integrations.google_auth import GoogleAuthError

log = logging.getLogger(__name__)
router = APIRouter(tags=["google"])

# Trocado nos testes, para não abrir navegador.
open_browser = webbrowser.open


def _auth_or_400() -> google_auth.GoogleAuth:
    reason = google_auth.unavailable_reason()
    auth = google_auth.get_auth()
    if reason or auth is None:
        raise HTTPException(400, reason or "O login com Google não está disponível.")
    return auth


@router.get("/api/google/status")
async def google_status() -> dict[str, Any]:
    reason = await asyncio.to_thread(google_auth.unavailable_reason)
    auth = google_auth.get_auth()
    account = None
    if not reason and auth is not None:
        account = await asyncio.to_thread(auth.public_account)
    return {
        "available": not reason,
        "reason": reason,
        "connected": account is not None,
        "email": account["email"] if account else "",
    }


@router.post("/api/google/login")
async def google_login(request: Request) -> dict[str, Any]:
    """Devolve a URL de login do Google e abre o navegador nela."""
    auth = _auth_or_400()
    port = request.url.port or 80
    # Sempre 127.0.0.1: o Google aceita qualquer porta no loopback para o
    # cliente "app para computador", e o retorno cai neste mesmo servidor.
    redirect_uri = f"http://127.0.0.1:{port}{google_auth.CALLBACK_PATH}"
    url = auth.start(redirect_uri)
    try:
        await asyncio.to_thread(open_browser, url)
    except Exception as exc:  # noqa: BLE001 - sem navegador, a tela mostra o link
        log.info("Não deu para abrir o navegador no login com Google: %s", exc)
    return {"url": url}


_PAGE = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Interlinear</title>
<style>body{{font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem;line-height:1.5}}</style>
</head><body><h1>{title}</h1><p>{body}</p></body></html>
"""


@router.get(google_auth.CALLBACK_PATH, response_class=HTMLResponse)
async def google_callback(state: str = "", code: str = "", error: str = "") -> HTMLResponse:
    """Retorno do navegador depois da tela do Google."""
    try:
        auth = _auth_or_400()
        account = await asyncio.to_thread(auth.finish, state=state, code=code, error=error)
    except HTTPException as exc:
        return _page("Login com Google indisponível", str(exc.detail), 400)
    except GoogleAuthError as exc:
        return _page("Não deu para entrar com o Google", exc.message, 400)
    email = account["email"] if account else ""
    return _page(
        "Pronto, pode voltar ao Interlinear",
        f"Os livros serão enviados de {email}. Aprove este endereço na Amazon "
        "(Preferências → Configurações de documentos pessoais → Lista de e-mails "
        "aprovados) para o Kindle aceitar os envios.",
        200,
    )


def _page(title: str, body: str, status: int) -> HTMLResponse:
    return HTMLResponse(
        _PAGE.format(title=html.escape(title), body=html.escape(body)), status_code=status
    )


@router.post("/api/google/logout")
async def google_logout() -> dict[str, Any]:
    """Revoga no Google e apaga do chaveiro; sem internet, apaga mesmo assim."""
    auth = google_auth.get_auth()
    if auth is None:
        return {"ok": True, "warning": ""}
    warning = await asyncio.to_thread(auth.logout)
    return {"ok": True, "warning": warning}
