"""Chaveiro em memória para os testes (o container não tem chaveiro de verdade).

O `keyring` descobre os backends procurando todas as subclasses de
KeyringBackend que se dizem viáveis. Uma subclasse com prioridade fixa seria
escolhida sozinha pelo resto da suíte assim que este módulo fosse importado.
Por isso a prioridade levanta erro (backend inviável) até o teste ligá-lo
com `usar()`.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import keyring
from keyring.backend import KeyringBackend
from keyring.backends import fail
from keyring.compat import properties
from keyring.errors import PasswordDeleteError


class MemoryKeyring(KeyringBackend):
    ligado = False

    @properties.classproperty
    def priority(cls) -> float:
        if not cls.ligado:
            raise RuntimeError("chaveiro de teste desligado")
        return 1

    def __init__(self) -> None:
        super().__init__()
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.items.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.items[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.items:
            raise PasswordDeleteError("não existe")
        del self.items[(service, username)]


@contextmanager
def usar() -> Iterator[MemoryKeyring]:
    """Troca o chaveiro pelo de memória enquanto durar o bloco."""
    before = keyring.get_keyring()
    MemoryKeyring.ligado = True
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    try:
        yield backend
    finally:
        keyring.set_keyring(before)
        MemoryKeyring.ligado = False


@contextmanager
def sem_chaveiro() -> Iterator[None]:
    """Força o backend que só falha, como no container."""
    before = keyring.get_keyring()
    keyring.set_keyring(fail.Keyring())
    try:
        yield
    finally:
        keyring.set_keyring(before)
