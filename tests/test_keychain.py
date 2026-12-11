"""Segredos no chaveiro (integrations/keychain.py).

O container não tem chaveiro: o `keyring` cai no backend "fail". Os testes
conferem esse caso como ele é de verdade e usam um chaveiro em memória para
o caso em que existe.
"""

from __future__ import annotations

import sys
from pathlib import Path

import chaveiro_falso
import pytest
from keyring.backends import fail
from keyring.core import _detect_backend

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from interlinear.integrations import keychain  # noqa: E402
from interlinear.integrations.keychain import SecretStoreUnavailable  # noqa: E402


@pytest.fixture
def memoria():
    with chaveiro_falso.usar() as backend:
        yield backend


@pytest.fixture
def sem_chaveiro():
    with chaveiro_falso.sem_chaveiro():
        yield


def test_no_container_o_keyring_nao_tem_chaveiro():
    # O retrato do container (Linux sem Secret Service): a detecção, feita do
    # zero, cai no backend "fail". O chaveiro de teste desligado não conta.
    assert isinstance(_detect_backend(), fail.Keyring)
    with chaveiro_falso.sem_chaveiro():
        assert not keychain.available()


def test_guarda_le_e_apaga(memoria):
    assert keychain.available()
    keychain.set_secret("smtp", "senha")
    assert memoria.items == {("Interlinear", "smtp"): "senha"}
    assert keychain.get_secret("smtp") == "senha"
    keychain.delete_secret("smtp")
    assert keychain.get_secret("smtp") == ""


def test_apagar_o_que_nao_existe_nao_e_erro(memoria):
    keychain.delete_secret("nada")


@pytest.mark.parametrize(
    "call",
    [
        lambda: keychain.get_secret("x"),
        lambda: keychain.set_secret("x", "y"),
        lambda: keychain.delete_secret("x"),
    ],
)
def test_sem_chaveiro_o_erro_e_claro(sem_chaveiro, call):
    with pytest.raises(SecretStoreUnavailable) as caught:
        call()
    assert "chaveiro" in caught.value.message
