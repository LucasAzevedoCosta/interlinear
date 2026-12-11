"""Mensagem com o EPUB anexado e o envio por SMTP.

A Amazon não tem API para o Send to Kindle: o único caminho automatizável é
mandar um e-mail com o arquivo anexado para o endereço `@kindle.com` da
pessoa. A mensagem é montada uma vez (`build_message`) e cada forma de envio
só a entrega (`MailSender`): o SMTP aqui, a Gmail API na Fase 3.

É uma integração sem retorno: o app sabe que o servidor aceitou a mensagem,
nunca se o livro chegou. Por isso uma regra fixa (decisão do usuário,
2026-12-11): **depois que o servidor aceitou, nunca se reenvia sozinho.**
Mandar o mesmo livro de novo conta para os limites da Amazon (códigos
E010 a E012, que chegam a suspender o Send to Kindle). Só se tenta de novo o
que falhou antes da aceitação, e uma falha que deixa a dúvida (a conexão caiu
no meio do envio) não é repetida.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
from typing import Protocol

log = logging.getLogger(__name__)

EPUB_MAINTYPE, EPUB_SUBTYPE = "application", "epub+zip"
KINDLE_DOMAIN = "kindle.com"
SMTP_SECURITY = ("ssl", "starttls")

# Outlook.com e Hotmail só aceitam login moderno (OAuth2) desde 16/09/2024:
# senha, até senha de app, é recusada (docs-local/envio-kindle-fase0.md).
OUTLOOK_HOSTS = frozenset({"smtp-mail.outlook.com"})
OUTLOOK_WARNING = (
    "A Microsoft não aceita mais senha no SMTP do Outlook.com e do Hotmail, nem senha "
    "de app: só login moderno, que o Interlinear ainda não faz. Use outro e-mail."
)


class MailError(Exception):
    """Falha no envio, com mensagem pronta para quem usa o app.

    `retryable`: a falha foi antes de o servidor aceitar a mensagem e é
    passageira; vale tentar de novo. Nunca é verdade depois da aceitação.
    """

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


def kindle_address(address: str) -> str:
    """O endereço de destino, conferido: só `@kindle.com`.

    Impede que a rota de envio vire um jeito de mandar e-mail para qualquer
    lugar em nome da pessoa.
    """
    cleaned = (address or "").strip()
    try:
        parsed = Address(addr_spec=cleaned)
    except (ValueError, IndexError, HeaderParseError) as exc:
        raise MailError(f"'{cleaned}' não é um endereço de e-mail válido.") from exc
    if not parsed.username or parsed.domain.lower() != KINDLE_DOMAIN:
        raise MailError(
            f"'{cleaned}' não é um endereço do Kindle. Use o endereço que termina em "
            "@kindle.com (Amazon: Preferências → Configurações de documentos pessoais)."
        )
    return f"{parsed.username}@{KINDLE_DOMAIN}"


def build_message(
    *, sender: str, to: str, subject: str, epub_path: Path, filename: str
) -> EmailMessage:
    """O e-mail com o EPUB anexado, igual para todas as formas de envio."""
    message = EmailMessage()
    message["From"] = sender
    message["To"] = kindle_address(to)
    message["Subject"] = subject
    message["Message-ID"] = make_msgid(domain="interlinear.local")
    message.set_content("Enviado pelo Interlinear.\n")
    message.add_attachment(
        Path(epub_path).read_bytes(),
        maintype=EPUB_MAINTYPE,
        subtype=EPUB_SUBTYPE,
        filename=filename,
    )
    return message


class MailSender(Protocol):
    """Entrega uma mensagem pronta. Levanta MailError se não conseguir."""

    def send(self, message: EmailMessage) -> None: ...


@dataclass
class SmtpConfig:
    host: str
    port: int
    security: str  # "ssl" (porta 465) ou "starttls" (587)
    username: str
    password: str

    def __repr__(self) -> str:
        # A senha nunca aparece em log nem em mensagem de erro.
        return (
            f"SmtpConfig(host={self.host!r}, port={self.port}, "
            f"security={self.security!r}, username={self.username!r})"
        )


def smtp_host_warning(host: str) -> str:
    """Aviso para servidores que sabidamente recusam senha, ou vazio."""
    return OUTLOOK_WARNING if host.strip().lower().rstrip(".") in OUTLOOK_HOSTS else ""


class SmtpSender:
    """Envio por SMTP, sempre com TLS: SSL direto (465) ou STARTTLS (587)."""

    def __init__(
        self,
        config: SmtpConfig,
        *,
        timeout: float = 60.0,
        smtp_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP,
        smtp_ssl_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP_SSL,
    ) -> None:
        if config.security not in SMTP_SECURITY:
            raise MailError(
                "O SMTP precisa de TLS: escolha SSL (porta 465) ou STARTTLS (porta 587)."
            )
        warning = smtp_host_warning(config.host)
        if warning:
            raise MailError(warning)
        self.config = config
        self.timeout = timeout
        self._smtp = smtp_factory
        self._smtp_ssl = smtp_ssl_factory

    def _connect(self) -> smtplib.SMTP:
        config = self.config
        context = ssl.create_default_context()
        if config.security == "ssl":
            return self._smtp_ssl(config.host, config.port, timeout=self.timeout, context=context)
        client = self._smtp(config.host, config.port, timeout=self.timeout)
        client.ehlo()
        if not client.has_extn("starttls"):
            client.close()
            raise MailError(
                f"O servidor {config.host} não oferece STARTTLS. O Interlinear não manda a "
                "senha sem criptografia."
            )
        client.starttls(context=context)
        client.ehlo()
        return client

    def check_login(self) -> None:
        """Conecta e autentica, sem mandar nada. Para conferir os dados."""
        client = self._open()
        try:
            client.quit()
        except smtplib.SMTPException:
            client.close()

    def _open(self) -> smtplib.SMTP:
        """Conexão autenticada. Tudo aqui é antes de a mensagem sair."""
        host = self.config.host
        try:
            client = self._connect()
        except MailError:
            raise
        except ssl.SSLError as exc:
            raise MailError(
                f"Falha no TLS com {host}: {exc.reason or exc}. Confira o servidor e a porta."
            ) from exc
        except (OSError, smtplib.SMTPException) as exc:
            raise MailError(
                f"Não deu para conectar a {host}:{self.config.port} ({exc.__class__.__name__}).",
                retryable=True,
            ) from exc

        try:
            client.login(self.config.username, self.config.password)
        except smtplib.SMTPAuthenticationError as exc:
            client.close()
            raise MailError(
                f"{host} recusou o usuário ou a senha. A maioria dos provedores exige uma "
                "senha de app, e não a senha normal da conta."
            ) from exc
        except smtplib.SMTPNotSupportedError as exc:
            client.close()
            raise MailError(f"{host} não aceita login por senha.") from exc
        except (OSError, smtplib.SMTPException) as exc:
            client.close()
            raise MailError(
                f"A conexão com {host} falhou no login ({exc.__class__.__name__}).",
                retryable=True,
            ) from exc
        return client

    def send(self, message: EmailMessage) -> None:
        client = self._open()
        host = self.config.host
        try:
            refused = client.send_message(message)
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused) as exc:
            client.close()
            raise MailError(f"{host} recusou o remetente ou o destino: {_smtp_reply(exc)}") from exc
        except smtplib.SMTPDataError as exc:
            # O servidor respondeu ao fim dos dados: recusou, não aceitou. 4xx é
            # recusa temporária e pode ser repetida; 5xx, não.
            client.close()
            raise MailError(
                f"{host} não aceitou a mensagem: {_smtp_reply(exc)}",
                retryable=400 <= exc.smtp_code < 500,
            ) from exc
        except (OSError, smtplib.SMTPException) as exc:
            # A conexão caiu no meio: não dá para saber se o servidor aceitou.
            # Na dúvida, não repete (o livro pode chegar duas vezes).
            client.close()
            raise MailError(
                f"A conexão com {host} caiu durante o envio. Não dá para saber se a "
                "mensagem saiu: confira a pasta de enviados antes de mandar de novo."
            ) from exc
        if refused:
            client.close()
            raise MailError(f"{host} recusou o destino {', '.join(refused)}.")
        try:
            client.quit()
        except (OSError, smtplib.SMTPException):
            # A mensagem já foi aceita; o QUIT é só cortesia.
            client.close()


def _smtp_reply(exc: smtplib.SMTPException) -> str:
    code = getattr(exc, "smtp_code", "")
    error = getattr(exc, "smtp_error", b"")
    if isinstance(error, bytes):
        error = error.decode("utf-8", "replace")
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        code, error = next(iter(exc.recipients.values()), ("", b""))
        error = error.decode("utf-8", "replace") if isinstance(error, bytes) else error
    return f"{code} {error}".strip()


def deliver(
    sender: MailSender,
    message: EmailMessage,
    *,
    attempts: int = 3,
    delay: float = 2.0,
    sleep: Callable[[float], None] | None = None,
) -> None:
    """Entrega com espera exponencial, só para falhas antes da aceitação."""
    sleep = sleep or time.sleep
    for attempt in range(1, attempts + 1):
        try:
            sender.send(message)
            return
        except MailError as exc:
            if not exc.retryable or attempt == attempts:
                raise
            log.warning(
                "Envio: tentativa %d/%d falhou (%s). Nova tentativa em %.0fs",
                attempt,
                attempts,
                exc.message,
                delay,
            )
            sleep(delay)
            delay *= 2
