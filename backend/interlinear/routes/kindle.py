"""Rotas do envio ao Kindle: preferências, teste do SMTP, envio e acompanhamento.

O envio roda em segundo plano (gerar o EPUB, conferir, mandar), e a tela
acompanha por GET /api/kindle/jobs/{id}, como na tradução. É uma integração
sem retorno: "done" quer dizer que o servidor de e-mail aceitou a mensagem,
não que o livro chegou ao Kindle.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, HTTPException

from ..core.epub_check import check_epub, has_errors, size_limit
from ..core.epub_write import LAYOUTS, write_epub
from ..deps import get_settings_store, get_store
from ..integrations import google_auth, kindle
from ..integrations.mail import MailError, MailSender, SmtpSender, build_message, deliver
from .projects import export_filename

log = logging.getLogger(__name__)
router = APIRouter(tags=["kindle"])

SENT_NOTE = (
    "Enviado para o Kindle. Se não aparecer em alguns minutos, confira seu e-mail: "
    "a Amazon avisa quando recusa um arquivo."
)


# --- Preferências ------------------------------------------------------------------


def _load_settings() -> kindle.KindleSettings:
    return kindle.KindleSettings.from_dict(get_settings_store().load().kindle)


@router.get("/api/kindle/settings")
async def get_kindle_settings() -> dict[str, Any]:
    return {"kindle": kindle.redacted(_load_settings())}


@router.put("/api/kindle/settings")
async def put_kindle_settings(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Grava as preferências. `password`: texto grava no chaveiro, "" apaga,
    ausente mantém. A senha nunca vai para o settings.json."""
    try:
        validated = kindle.validate(payload)
        if validated.method == "google" and (reason := google_auth.unavailable_reason()):
            raise kindle.KindleSettingsError(reason)
        if "password" in payload and payload["password"] is not None:
            await asyncio.to_thread(kindle.save_password, str(payload["password"]))
    except kindle.KindleSettingsError as exc:
        raise HTTPException(400, str(exc)) from exc

    store = get_settings_store()
    settings = store.load()
    settings.kindle = validated.to_dict()
    store.save(settings)
    return {"kindle": kindle.redacted(validated)}


@router.get("/api/projects/{project_id}/kindle-history")
async def kindle_history(project_id: str) -> dict[str, Any]:
    """Os envios que o servidor de e-mail aceitou, do mais antigo ao mais novo
    (a tela inverte)."""
    store = get_store()
    if store.get_meta(project_id) is None:
        raise HTTPException(404, "Projeto não encontrado")
    sends = await asyncio.to_thread(kindle.load_history, store.project_dir(project_id))
    return {"sends": sends}


@router.post("/api/kindle/test")
async def test_kindle_smtp() -> dict[str, Any]:
    """Conecta e autentica no SMTP, sem mandar e-mail (decisão do usuário,
    2026-12-11): não cria documento no Kindle nem conta para os limites da
    Amazon."""
    try:
        sender = SmtpSender(kindle.smtp_config(_load_settings()))
        await asyncio.to_thread(sender.check_login)
    except MailError as exc:
        raise HTTPException(400, exc.message) from exc
    return {"ok": True, "message": "O servidor aceitou o usuário e a senha."}


# --- Tarefas de envio --------------------------------------------------------------


@dataclass
class SendJob:
    id: str
    project_id: str
    destination: dict[str, str]
    layout: str
    status: str = "running"  # running | done | error
    # preparing (gerando o EPUB) | checking | sending
    stage: str = "preparing"
    error: str = ""
    problems: list[dict[str, str]] = field(default_factory=list)
    size_bytes: int | None = None
    note: str = ""
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "destination": self.destination,
            "layout": self.layout,
            "status": self.status,
            "stage": self.stage,
            "error": self.error,
            "problems": self.problems,
            "size_bytes": self.size_bytes,
            "note": self.note,
            "elapsed_seconds": round((self.finished_at or time.time()) - self.started_at, 1),
        }


class SendRegistry:
    """Os envios em memória. Um envio por vez em cada projeto."""

    def __init__(self) -> None:
        self._jobs: dict[str, SendJob] = {}

    def create(self, project_id: str, destination: dict[str, str], layout: str) -> SendJob:
        if any(j.project_id == project_id and j.status == "running" for j in self._jobs.values()):
            raise ValueError("Já existe um envio em andamento deste livro")
        job = SendJob(uuid.uuid4().hex[:12], project_id, destination, layout)
        self._jobs[job.id] = job
        self._prune()
        return job

    def get(self, job_id: str) -> SendJob | None:
        return self._jobs.get(job_id)

    def _prune(self, keep: int = 50) -> None:
        finished = sorted(
            (j for j in self._jobs.values() if j.status != "running"),
            key=lambda j: j.finished_at or 0,
        )
        while len(self._jobs) > keep and finished:
            self._jobs.pop(finished.pop(0).id, None)


sends = SendRegistry()
_tasks: set[asyncio.Task[None]] = set()


@router.post("/api/projects/{project_id}/send-to-kindle")
async def send_to_kindle(project_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Começa o envio do livro, no formato e para o Kindle escolhidos."""
    layout = str(payload.get("layout") or "")
    if layout not in LAYOUTS:
        raise HTTPException(400, f"Formato desconhecido: {layout or '(vazio)'}")
    settings = _load_settings()
    destination = settings.destination(str(payload.get("destination_id") or ""))
    if destination is None:
        raise HTTPException(400, "Escolha um dos Kindles cadastrados nas preferências.")

    store = get_store()
    if store.get_meta(project_id) is None:
        raise HTTPException(404, "Projeto não encontrado")

    # Confere antes de abrir a tarefa o que não depende do livro.
    try:
        route = await asyncio.to_thread(_route, settings)
    except MailError as exc:
        raise HTTPException(400, exc.message) from exc

    target = {"id": destination.id, "label": destination.label, "address": destination.address}
    try:
        job = sends.create(project_id, target, layout)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    async def run() -> None:
        try:
            await asyncio.to_thread(_send, job, route)
            job.status = "done"
            job.note = SENT_NOTE
        except MailError as exc:
            job.error = exc.message
            job.status = "error"
        except (FileNotFoundError, ValueError):
            job.error = "O projeto não existe mais."
            job.status = "error"
        except Exception as exc:  # noqa: BLE001
            log.exception("Envio ao Kindle falhou no projeto %s", project_id)
            job.error = f"Erro inesperado: {exc}"
            job.status = "error"
        finally:
            job.finished_at = time.time()

    # Guarda a referência: o asyncio só segura tarefas fracamente.
    task = asyncio.create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"job": job.to_dict()}


@dataclass
class _Route:
    """Como este envio sai: quem entrega, de que endereço, até que tamanho."""

    method: str
    sender: MailSender
    from_address: str
    max_bytes: int


def _route(settings: kindle.KindleSettings) -> _Route:
    """A forma de envio escolhida, pronta. MailError se não dá para usar."""
    if settings.method == "google":
        reason = google_auth.unavailable_reason()
        auth = google_auth.get_auth()
        if reason or auth is None:
            raise MailError(reason or "O login com Google não está disponível.")
        email = auth.email
        if not email:
            raise MailError(f"Nenhuma conta do Google conectada. {google_auth.LOGIN_AGAIN}")
        return _Route("google", google_auth.gmail_sender(auth), email, size_limit("google"))
    config = kindle.smtp_config(settings)
    return _Route("smtp", SmtpSender(config), config.username, size_limit("smtp", config.host))


def _send(job: SendJob, route: _Route) -> None:
    """Gera, confere e entrega (numa thread). MailError para o que a pessoa resolve."""
    sender, from_address = route.sender, route.from_address
    store = get_store()
    document = store.load_document(job.project_id, with_images=True)
    filename = export_filename(document, job.layout)

    with tempfile.TemporaryDirectory(prefix="interlinear-kindle-") as folder:
        path = write_epub(document, Path(folder) / filename, layout=job.layout)
        job.size_bytes = path.stat().st_size

        job.stage = "checking"
        problems = check_epub(path, max_bytes=route.max_bytes)
        job.problems = [p.to_dict() for p in problems]
        if has_errors(problems):
            raise MailError("O EPUB tem problemas que fariam a Amazon recusá-lo. Nada foi enviado.")

        job.stage = "sending"
        message = build_message(
            sender=from_address,
            to=job.destination["address"],
            subject=document.title,
            epub_path=path,
            filename=filename,
        )
        # Daqui em diante, o que o servidor aceitou não é reenviado (deliver).
        deliver(sender, message)

    entry = {
        "method": route.method,
        "from": from_address,
        "to": job.destination,
        "layout": job.layout,
        "size_bytes": job.size_bytes,
        "filename": filename,
    }
    try:
        with store.lock(job.project_id):
            if store.get_meta(job.project_id) is not None:
                kindle.record_send(store.project_dir(job.project_id), entry)
    except OSError:
        # O livro já saiu: falhar o histórico não pode virar "erro no envio",
        # senão a pessoa manda de novo.
        log.exception("Não deu para gravar o histórico de envios de %s", job.project_id)


@router.get("/api/kindle/jobs/{job_id}")
async def kindle_job(job_id: str) -> dict[str, Any]:
    job = sends.get(job_id)
    if job is None:
        raise HTTPException(404, "Envio não encontrado")
    return {"job": job.to_dict()}
