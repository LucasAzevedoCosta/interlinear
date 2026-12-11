"""Mensagem com o EPUB e envio por SMTP (integrations/mail.py), com servidor falso.

O servidor falso imita a interface do smtplib (ehlo, starttls, login,
send_message, quit) e registra o que aconteceu, para conferir TLS, login,
erros e, principalmente, que nada é reenviado depois de aceito.
"""

from __future__ import annotations

import smtplib
import ssl
import sys
from email import message_from_bytes, policy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from interlinear.integrations import mail  # noqa: E402
from interlinear.integrations.mail import (  # noqa: E402
    MailError,
    SmtpConfig,
    SmtpSender,
    build_message,
    deliver,
    kindle_address,
)

SENHA = "senha-de-app-secreta"
EPUB = b"PK\x03\x04epub-falso"


class FakeSMTP:
    """Um servidor SMTP de mentira, configurável por atributos de classe."""

    instances: list[FakeSMTP] = []
    offers_starttls = True
    login_error: Exception | None = None
    connect_error: Exception | None = None
    send_error: Exception | None = None
    refused: dict[str, tuple[int, bytes]] = {}

    def __init__(self, host, port, timeout=None, context=None):
        if type(self).connect_error is not None:
            raise type(self).connect_error
        self.host, self.port, self.context = host, port, context
        self.events: list[str] = ["ssl" if context is not None else "connect"]
        self.sent: list = []
        type(self).instances.append(self)

    def ehlo(self):
        self.events.append("ehlo")

    def has_extn(self, name):
        return name == "starttls" and self.offers_starttls

    def starttls(self, context=None):
        assert isinstance(context, ssl.SSLContext)
        self.events.append("starttls")

    def login(self, user, password):
        self.events.append(f"login:{user}")
        if self.login_error is not None:
            raise self.login_error

    def send_message(self, message):
        self.events.append("send")
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(message)
        return dict(self.refused)

    def quit(self):
        self.events.append("quit")

    def close(self):
        self.events.append("close")


@pytest.fixture
def fake(monkeypatch):
    class Server(FakeSMTP):
        instances = []

    return Server


def _sender(fake, security="starttls", host="smtp.mail.yahoo.com") -> SmtpSender:
    port = 465 if security == "ssl" else 587
    config = SmtpConfig(
        host=host, port=port, security=security, username="eu@yahoo.com", password=SENHA
    )
    return SmtpSender(config, smtp_factory=fake, smtp_ssl_factory=fake)


@pytest.fixture
def epub(tmp_path) -> Path:
    path = tmp_path / "Alice (traduzido).epub"
    path.write_bytes(EPUB)
    return path


def _message(epub: Path):
    return build_message(
        sender="eu@yahoo.com",
        to="leitora_abc@kindle.com",
        subject="Alice no País das Maravilhas",
        epub_path=epub,
        filename=epub.name,
    )


# --- Mensagem ------------------------------------------------------------------


def test_mensagem_montada(epub):
    message = _message(epub)
    parsed = message_from_bytes(message.as_bytes(), policy=policy.default)
    assert parsed["From"] == "eu@yahoo.com"
    assert parsed["To"] == "leitora_abc@kindle.com"
    assert parsed["Subject"] == "Alice no País das Maravilhas"
    attachments = list(parsed.iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_content_type() == "application/epub+zip"
    assert attachments[0].get_filename() == "Alice (traduzido).epub"
    assert attachments[0].get_content() == EPUB


@pytest.mark.parametrize(
    "address",
    [
        "leitora@gmail.com",
        "leitora@kindle.com.br",
        "leitora@free.kindle.com",
        "kindle.com",
        "",
        "a@b@kindle.com",
    ],
)
def test_destino_fora_do_kindle_e_recusado(address):
    with pytest.raises(MailError):
        kindle_address(address)


def test_destino_do_kindle_e_normalizado():
    assert kindle_address("  Leitora_ABC@Kindle.COM ") == "Leitora_ABC@kindle.com"


def test_mensagem_para_fora_do_kindle_nao_e_montada(epub):
    with pytest.raises(MailError):
        build_message(
            sender="a@b.com", to="x@gmail.com", subject="s", epub_path=epub, filename="x.epub"
        )


# --- TLS -------------------------------------------------------------------------


def test_starttls_antes_do_login(fake, epub):
    _sender(fake).send(_message(epub))
    server = fake.instances[0]
    assert server.events == [
        "connect",
        "ehlo",
        "starttls",
        "ehlo",
        "login:eu@yahoo.com",
        "send",
        "quit",
    ]
    assert len(server.sent) == 1


def test_ssl_direto(fake, epub):
    _sender(fake, security="ssl").send(_message(epub))
    server = fake.instances[0]
    assert server.events[0] == "ssl"
    assert isinstance(server.context, ssl.SSLContext)
    assert server.port == 465


def test_servidor_sem_starttls_e_recusado_antes_da_senha(fake, epub):
    fake.offers_starttls = False
    with pytest.raises(MailError, match="STARTTLS"):
        _sender(fake).send(_message(epub))
    assert not any(e.startswith("login") for e in fake.instances[0].events)


@pytest.mark.parametrize("security", ["", "none", "plain", "tls"])
def test_sem_tls_nao_e_aceito(fake, security):
    with pytest.raises(MailError, match="TLS"):
        _sender(fake, security=security)


def test_outlook_avisa_que_nao_aceita_senha(fake):
    with pytest.raises(MailError, match="Microsoft"):
        _sender(fake, host="SMTP-MAIL.outlook.com")
    assert mail.smtp_host_warning("smtp.mail.me.com") == ""


# --- Erros -------------------------------------------------------------------------


def test_senha_errada_da_mensagem_util_sem_a_senha(fake, epub):
    fake.login_error = smtplib.SMTPAuthenticationError(
        535, b"5.7.8 Bad credentials " + SENHA.encode()
    )
    with pytest.raises(MailError) as caught:
        _sender(fake).send(_message(epub))
    assert "senha de app" in caught.value.message
    assert SENHA not in caught.value.message
    assert not caught.value.retryable


def test_senha_fora_do_repr():
    config = SmtpConfig("smtp.mail.me.com", 587, "starttls", "eu@icloud.com", SENHA)
    assert SENHA not in repr(config)


def test_falha_de_conexao_pode_ser_repetida(fake, epub):
    fake.connect_error = ConnectionRefusedError()
    with pytest.raises(MailError) as caught:
        _sender(fake).send(_message(epub))
    assert caught.value.retryable


def test_recusa_temporaria_no_fim_dos_dados_pode_ser_repetida(fake, epub):
    fake.send_error = smtplib.SMTPDataError(451, b"try again later")
    with pytest.raises(MailError) as caught:
        _sender(fake).send(_message(epub))
    assert caught.value.retryable


def test_recusa_definitiva_nao_e_repetida(fake, epub):
    fake.send_error = smtplib.SMTPDataError(552, b"message too big")
    with pytest.raises(MailError) as caught:
        _sender(fake).send(_message(epub))
    assert not caught.value.retryable
    assert "552" in caught.value.message


def test_conexao_caindo_no_meio_do_envio_nao_e_repetida(fake, epub):
    fake.send_error = smtplib.SMTPServerDisconnected("caiu")
    with pytest.raises(MailError) as caught:
        _sender(fake).send(_message(epub))
    assert not caught.value.retryable
    assert "enviados" in caught.value.message


def test_destino_recusado(fake, epub):
    fake.send_error = smtplib.SMTPRecipientsRefused(
        {"leitora_abc@kindle.com": (550, b"no such user")}
    )
    with pytest.raises(MailError, match="550"):
        _sender(fake).send(_message(epub))


def test_check_login_nao_envia_nada(fake):
    _sender(fake).check_login()
    assert "send" not in fake.instances[0].events
    assert "login:eu@yahoo.com" in fake.instances[0].events


# --- Tentar de novo só antes da aceitação --------------------------------------------


class Scripted:
    """MailSender que falha conforme o roteiro e depois aceita."""

    def __init__(self, *errors: MailError):
        self.errors = list(errors)
        self.calls = 0

    def send(self, message):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)


def test_deliver_repete_falha_temporaria_com_espera_crescente():
    waits: list[float] = []
    sender = Scripted(MailError("x", retryable=True), MailError("y", retryable=True))
    deliver(sender, object(), attempts=3, delay=2.0, sleep=waits.append)
    assert sender.calls == 3
    assert waits == [2.0, 4.0]


def test_deliver_nao_repete_falha_definitiva():
    sender = Scripted(MailError("x", retryable=False))
    with pytest.raises(MailError):
        deliver(sender, object(), sleep=lambda _: None)
    assert sender.calls == 1


def test_deliver_nunca_reenvia_o_que_foi_aceito():
    sender = Scripted()
    deliver(sender, object(), sleep=lambda _: None)
    assert sender.calls == 1


def test_deliver_desiste_no_limite_de_tentativas():
    sender = Scripted(*[MailError("x", retryable=True)] * 5)
    with pytest.raises(MailError):
        deliver(sender, object(), attempts=3, sleep=lambda _: None)
    assert sender.calls == 3
