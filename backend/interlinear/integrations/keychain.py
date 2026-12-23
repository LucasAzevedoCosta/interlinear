"""Segredos no chaveiro do sistema (Keychain, Credential Manager, Secret Service).

A senha do SMTP (e, na Fase 3, o refresh token do Google) permite mandar
e-mail em nome da pessoa: é mais sensível que uma chave de IA, então não vai
para o settings.json (decisão do usuário, 2026-12-11). Fica no chaveiro, pela
biblioteca `keyring`.

Onde não há chaveiro (o container Docker, um Linux sem Secret Service), o
`keyring` cai no backend "fail" e toda operação levanta NoKeyringError. Aqui
isso vira SecretStoreUnavailable, com mensagem clara. Não há plano B
automático: gravar em outro lugar é decisão do usuário, ainda em aberto.
"""

from __future__ import annotations

import keyring
from keyring.errors import KeyringError, NoKeyringError, PasswordDeleteError

SERVICE = "Interlinear"

UNAVAILABLE = (
    "Não há chaveiro do sistema disponível para guardar a senha (no Docker e em "
    "Linux sem Secret Service, o chaveiro não existe)."
)


class SecretStoreUnavailable(Exception):
    """Sem chaveiro do sistema."""

    def __init__(self, detail: str = "") -> None:
        super().__init__(UNAVAILABLE)
        self.message = UNAVAILABLE
        self.detail = detail


def available() -> bool:
    """Se existe um chaveiro de verdade (e não o backend que só falha)."""
    try:
        backend = keyring.get_keyring()
    except KeyringError:
        return False
    return getattr(backend, "priority", 0) > 0


def _call(function, *args):
    try:
        return function(*args)
    except NoKeyringError as exc:
        raise SecretStoreUnavailable(str(exc)) from exc


def get_secret(name: str) -> str:
    """O segredo guardado com esse nome, ou vazio."""
    return _call(keyring.get_password, SERVICE, name) or ""


def set_secret(name: str, value: str) -> None:
    _call(keyring.set_password, SERVICE, name, value)


def delete_secret(name: str) -> None:
    """Apaga, sem erro se já não existia."""
    try:
        _call(keyring.delete_password, SERVICE, name)
    except PasswordDeleteError:
        pass
