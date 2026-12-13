"""Preferências do envio ao Kindle, senha do SMTP e histórico de envios.

As preferências ficam no settings.json, na seção "kindle", sem segredo
nenhum: a lista de Kindles (com nome) e os dados do SMTP. A senha do SMTP
vem, nesta ordem (decisões do usuário, 2026-12-11):

1. da variável de ambiente INTERLINEAR_SMTP_PASSWORD, como as chaves de IA
   (é o caminho no Docker, onde não há chaveiro);
2. do chaveiro do sistema.

Sem as duas, o SMTP fica indisponível com mensagem explicando. Nada disso
vai para o disco.

O histórico de envios fica em `kindle-envios.json`, na pasta do projeto,
separado do JSON do livro.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.epub_check import SEND_METHODS
from . import keychain
from .mail import (
    OUTLOOK_HOSTS,
    OUTLOOK_WARNING,
    SMTP_SECURITY,
    MailError,
    SmtpConfig,
    kindle_address,
    smtp_host_warning,
)

# Nomes (da variável e do item no chaveiro), não senhas: o bandit se engana.
PASSWORD_ENV = "INTERLINEAR_SMTP_PASSWORD"  # nosec B105
PASSWORD_SECRET = "smtp"  # nosec B105
HISTORY_FILE = "kindle-envios.json"

# Servidor, porta e segurança de cada provedor (docs-local/envio-kindle-fase0.md).
# Todos pedem senha de app. Outlook fica de fora: a Microsoft não aceita mais
# senha no SMTP (decisão do usuário, 2026-12-11).
SMTP_PRESETS: dict[str, dict[str, Any]] = {
    "gmail": {"label": "Gmail", "host": "smtp.gmail.com", "port": 465, "security": "ssl"},
    "icloud": {"label": "iCloud", "host": "smtp.mail.me.com", "port": 587, "security": "starttls"},
    "yahoo": {"label": "Yahoo", "host": "smtp.mail.yahoo.com", "port": 465, "security": "ssl"},
    "other": {"label": "Outro", "host": "", "port": 587, "security": "starttls"},
}

MAX_DESTINATIONS = 15  # a Amazon aceita até 15 destinatários por e-mail; mais é exagero


class KindleSettingsError(ValueError):
    """Preferência inválida, com mensagem para quem usa."""


@dataclass
class Destination:
    id: str
    label: str
    address: str


@dataclass
class SmtpSettings:
    preset: str = "other"
    host: str = ""
    port: int = 587
    security: str = "starttls"
    username: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.host and self.username)


@dataclass
class KindleSettings:
    destinations: list[Destination] = field(default_factory=list)
    # Forma de envio: "smtp" ou "google" (Gmail API, só no app instalado).
    method: str = "smtp"
    smtp: SmtpSettings = field(default_factory=SmtpSettings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "destinations": [asdict(d) for d in self.destinations],
            "method": self.method,
            "smtp": asdict(self.smtp),
        }

    @classmethod
    def from_dict(cls, data: Any) -> KindleSettings:
        """Lê o que está gravado, descartando o que não faz sentido."""
        data = data if isinstance(data, dict) else {}
        destinations = []
        for item in data.get("destinations") or []:
            if isinstance(item, dict) and item.get("id") and item.get("address"):
                destinations.append(
                    Destination(str(item["id"]), str(item.get("label", "")), str(item["address"]))
                )
        raw = data.get("smtp") if isinstance(data.get("smtp"), dict) else {}
        try:
            port = int(raw.get("port", 587))
        except (TypeError, ValueError):
            port = 587
        smtp = SmtpSettings(
            preset=str(raw.get("preset", "other")),
            host=str(raw.get("host", "")),
            port=port,
            security=str(raw.get("security", "starttls")),
            username=str(raw.get("username", "")),
        )
        method = data.get("method") if data.get("method") in SEND_METHODS else "smtp"
        return cls(destinations=destinations, method=method, smtp=smtp)

    def destination(self, destination_id: str) -> Destination | None:
        return next((d for d in self.destinations if d.id == destination_id), None)


def validate(payload: dict[str, Any]) -> KindleSettings:
    """Preferências vindas da tela, conferidas. Levanta KindleSettingsError."""
    destinations: list[Destination] = []
    seen: set[str] = set()
    raw_destinations = payload.get("destinations") or []
    if not isinstance(raw_destinations, list):
        raise KindleSettingsError("A lista de Kindles é inválida.")
    if len(raw_destinations) > MAX_DESTINATIONS:
        raise KindleSettingsError(f"No máximo {MAX_DESTINATIONS} Kindles.")
    for item in raw_destinations:
        if not isinstance(item, dict):
            raise KindleSettingsError("A lista de Kindles é inválida.")
        label = str(item.get("label") or "").strip()
        if not label:
            raise KindleSettingsError("Dê um nome a cada Kindle (por exemplo, 'Kindle da sala').")
        try:
            address = kindle_address(str(item.get("address") or ""))
        except MailError as exc:
            raise KindleSettingsError(exc.message) from exc
        if address.lower() in seen:
            raise KindleSettingsError(f"{address} aparece duas vezes.")
        seen.add(address.lower())
        destination_id = str(item.get("id") or "").strip() or uuid.uuid4().hex[:8]
        destinations.append(Destination(destination_id, label, address))

    raw = payload.get("smtp") or {}
    if not isinstance(raw, dict):
        raise KindleSettingsError("Os dados do SMTP são inválidos.")
    preset = str(raw.get("preset") or "other")
    if preset not in SMTP_PRESETS:
        raise KindleSettingsError(f"Provedor desconhecido: {preset}.")
    defaults = SMTP_PRESETS[preset]
    host = str(raw.get("host") or defaults["host"]).strip().lower().rstrip(".")
    security = str(raw.get("security") or defaults["security"])
    try:
        port = int(raw.get("port") or defaults["port"])
    except (TypeError, ValueError) as exc:
        raise KindleSettingsError("A porta do SMTP tem de ser um número.") from exc
    if not 1 <= port <= 65535:
        raise KindleSettingsError("A porta do SMTP tem de ficar entre 1 e 65535.")
    if security not in SMTP_SECURITY:
        raise KindleSettingsError(
            "O SMTP precisa de TLS: escolha SSL (porta 465) ou STARTTLS (porta 587)."
        )
    warning = smtp_host_warning(host)
    if warning:
        raise KindleSettingsError(warning)
    username = str(raw.get("username") or "").strip()
    smtp = SmtpSettings(preset=preset, host=host, port=port, security=security, username=username)
    method = str(payload.get("method") or "smtp")
    if method not in SEND_METHODS:
        raise KindleSettingsError(f"Forma de envio desconhecida: {method}.")
    return KindleSettings(destinations=destinations, method=method, smtp=smtp)


# --- Senha -------------------------------------------------------------------------


def password_source() -> str:
    """De onde viria a senha agora: "env", "keychain" ou "" (nenhuma)."""
    if os.environ.get(PASSWORD_ENV):
        return "env"
    try:
        if keychain.available() and keychain.get_secret(PASSWORD_SECRET):
            return "keychain"
    except keychain.SecretStoreUnavailable:
        pass
    return ""


def unavailable_message() -> str:
    if keychain.available():
        return "Falta a senha do SMTP: informe-a nas preferências do envio ao Kindle."
    return (
        f"{keychain.UNAVAILABLE} Defina a senha na variável de ambiente {PASSWORD_ENV} "
        "(no Docker, no compose.yaml ou no .env) e reinicie o Interlinear."
    )


def smtp_password() -> str:
    """A senha do SMTP. Levanta MailError se não houver."""
    from_env = os.environ.get(PASSWORD_ENV)
    if from_env:
        return from_env
    try:
        stored = keychain.get_secret(PASSWORD_SECRET)
    except keychain.SecretStoreUnavailable:
        stored = ""
    if not stored:
        raise MailError(unavailable_message())
    return stored


def save_password(password: str) -> None:
    """Grava no chaveiro (vazio apaga). Sem chaveiro, KindleSettingsError."""
    try:
        if password:
            keychain.set_secret(PASSWORD_SECRET, password)
        else:
            keychain.delete_secret(PASSWORD_SECRET)
    except keychain.SecretStoreUnavailable as exc:
        raise KindleSettingsError(
            f"{keychain.UNAVAILABLE} A senha não foi gravada. Use a variável de ambiente "
            f"{PASSWORD_ENV} (no Docker, no compose.yaml ou no .env) e reinicie o Interlinear."
        ) from exc


def smtp_config(settings: KindleSettings) -> SmtpConfig:
    smtp = settings.smtp
    if not smtp.configured:
        raise MailError("Configure o SMTP (servidor e usuário) antes de enviar.")
    return SmtpConfig(smtp.host, smtp.port, smtp.security, smtp.username, smtp_password())


def redacted(settings: KindleSettings) -> dict[str, Any]:
    """Para a tela: as preferências e de onde vem a senha, nunca a senha."""
    data = settings.to_dict()
    has_keychain = keychain.available()
    source = password_source()
    data["password"] = {
        "source": source,
        "env": PASSWORD_ENV,
        # O texto de "sem chaveiro e sem variável", para a tela não copiar.
        "message": unavailable_message() if not source and not has_keychain else "",
    }
    data["keychain_available"] = has_keychain
    # Servidores que o backend recusa, com o aviso, para a tela avisar na hora.
    data["host_warnings"] = {host: OUTLOOK_WARNING for host in OUTLOOK_HOSTS}
    data["presets"] = SMTP_PRESETS
    return data


# --- Histórico ---------------------------------------------------------------------


def history_path(project_dir: Path) -> Path:
    return Path(project_dir) / HISTORY_FILE


def load_history(project_dir: Path) -> list[dict[str, Any]]:
    path = history_path(project_dir)
    try:
        data = json.loads(path.read_text("utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return []
    sends = data.get("sends") if isinstance(data, dict) else None
    return sends if isinstance(sends, list) else []


def record_send(project_dir: Path, entry: dict[str, Any]) -> dict[str, Any]:
    """Acrescenta um envio aceito ao histórico do projeto."""
    from ..core.storage import _atomic_write_json

    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}
    sends = load_history(project_dir)
    sends.append(entry)
    _atomic_write_json(history_path(project_dir), {"sends": sends})
    return entry
