"""Rotas de configuração de IA e de tradução."""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

import httpx
from fastapi import APIRouter, Body, HTTPException

from ..ai.base import Message, ProviderConfig, ProviderError
from ..ai.providers import (
    PROVIDER_CATALOG,
    build_provider,
    claude_login_terminal,
    claude_logout,
    claude_status,
)
from ..ai.translator import Progress, TranslationSettings, Translator
from ..config import REVIEW_MODES, ProviderProfile, Settings, clamp_threshold
from ..core.blocks import TRANSLATABLE, Block, Document
from ..core.importer import LANGUAGES
from ..core.sentences import is_aligned
from ..core.storage import ProjectMeta
from ..deps import get_settings_store, get_store
from ..jobs import registry

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["ai"])


# --------------------------------------------------------------------------
# Configurações
# --------------------------------------------------------------------------


@router.get("/providers/catalog")
async def provider_catalog() -> dict[str, Any]:
    """Os tipos de provedor suportados, para montar o formulário."""
    return {"catalog": PROVIDER_CATALOG}


@router.get("/settings")
async def read_settings() -> dict[str, Any]:
    """Devolve as preferências sem expor as chaves inteiras."""
    return {"settings": get_settings_store().load().redacted()}


@router.put("/settings")
async def write_settings(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Salva as preferências gerais (idiomas, estilo, concorrência)."""
    store = get_settings_store()
    settings = store.load()

    for name in ("source_language", "target_language", "style_notes"):
        if name in payload:
            setattr(settings, name, str(payload[name]))

    for name in ("batch_chars", "concurrency", "context_blocks"):
        if name in payload:
            try:
                setattr(settings, name, int(payload[name]))
            except (TypeError, ValueError):
                raise HTTPException(400, f"Valor inválido para {name}") from None

    if "glossary" in payload:
        glossary = payload["glossary"]
        if not isinstance(glossary, dict):
            raise HTTPException(400, "Glossário deve ser um objeto termo/tradução")
        settings.glossary = {str(k): str(v) for k, v in glossary.items() if str(k).strip()}

    if "active_provider_id" in payload:
        settings.active_provider_id = str(payload["active_provider_id"])

    if "review_mode" in payload:
        if payload["review_mode"] not in REVIEW_MODES:
            raise HTTPException(400, "Modo de revisão inválido")
        settings.review_mode = payload["review_mode"]
    if "review_threshold" in payload:
        settings.review_threshold = clamp_threshold(payload["review_threshold"])
    if "review_after_import" in payload:
        settings.review_after_import = bool(payload["review_after_import"])

    settings.concurrency = max(1, min(settings.concurrency, 16))
    settings.batch_chars = max(500, min(settings.batch_chars, 20_000))
    settings.context_blocks = max(0, min(settings.context_blocks, 5))

    store.save(settings)
    return {"settings": settings.redacted()}


@router.post("/providers")
async def upsert_provider(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Cria ou atualiza um perfil de provedor.

    Uma chave vazia num perfil que já existe significa "manter a chave atual",
    para que o usuário possa trocar o modelo sem redigitar a chave.
    """
    store = get_settings_store()
    settings = store.load()

    kind = str(payload.get("kind", "")).strip()
    if not kind:
        raise HTTPException(400, "Informe o tipo do provedor")

    profile_id = str(payload.get("id") or uuid.uuid4().hex[:8])
    existing = next((p for p in settings.providers if p.id == profile_id), None)

    api_key = str(payload.get("api_key") or "")
    base_url = str(payload.get("base_url") or "")
    # O Claude pela assinatura não fala com a API: guardar uma chave nesse
    # perfil só deixaria um segredo parado onde ninguém vai usá-lo.
    if kind == "claude_cli":
        api_key = ""
    elif not api_key and existing:
        # Manter a chave só faz sentido se ela continuar indo para o mesmo
        # lugar. Trocar o endereço sem redigitar a chave seria o jeito de
        # desviá-la para outro servidor.
        if existing.api_key and base_url.rstrip("/") != existing.base_url.rstrip("/"):
            raise HTTPException(400, "Ao trocar o endereço do provedor, digite a chave de novo")
        api_key = existing.api_key

    profile = ProviderProfile(
        id=profile_id,
        label=str(payload.get("label") or kind),
        kind=kind,
        model=str(payload.get("model") or ""),
        base_url=base_url,
        api_key=api_key,
        temperature=float(payload.get("temperature", 0.2)),
        max_tokens=int(payload.get("max_tokens", 4096)),
    )

    if existing:
        settings.providers[settings.providers.index(existing)] = profile
    else:
        settings.providers.append(profile)

    if not settings.active_provider_id:
        settings.active_provider_id = profile.id

    store.save(settings)
    return {"provider": profile.redacted(), "settings": settings.redacted()}


@router.delete("/providers/{provider_id}")
async def delete_provider(provider_id: str) -> dict[str, Any]:
    store = get_settings_store()
    settings = store.load()
    settings.providers = [p for p in settings.providers if p.id != provider_id]
    if settings.active_provider_id == provider_id:
        settings.active_provider_id = settings.providers[0].id if settings.providers else ""
    store.save(settings)
    return {"settings": settings.redacted()}


@router.get("/claude/status")
async def get_claude_status() -> dict[str, Any]:
    """Se o Claude Code está instalado e logado com a assinatura, e em que plano."""
    return {"claude": await claude_status()}


@router.post("/claude/login")
async def open_claude_login() -> dict[str, Any]:
    """Abre o login do Claude Code numa janela de terminal desta máquina.

    O Interlinear não faz o login nem toca no código de autorização: ele só
    dá a partida no binário oficial numa janela do usuário, e depois lê o
    `claude auth status` como já fazia. Não recebe nada do navegador.

    É POST porque muda algo na máquina (abre uma janela), e assim o
    middleware `local_only` confere o Origin do pedido.
    """
    try:
        login = await claude_login_terminal()
    except ProviderError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"login": login, "claude": await claude_status()}


@router.post("/claude/logout")
async def logout_claude() -> dict[str, Any]:
    """Sai da conta Claude do Interlinear (o Claude Code da pessoa não muda)."""
    try:
        await claude_logout()
    except ProviderError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"claude": await claude_status()}


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: str) -> dict[str, Any]:
    """Faz uma chamada mínima para confirmar que chave, URL e modelo funcionam."""
    settings = get_settings_store().load()
    provider, _ = _resolve_provider(settings, provider_id)

    account: dict[str, Any] = {}
    async with httpx.AsyncClient(follow_redirects=True) as client:
        try:
            # Provedores pela assinatura dizem em que plano estão logados.
            if hasattr(provider, "account"):
                account = await provider.account()
            completion = await provider.complete(
                [
                    Message(role="system", content="Responda em uma palavra."),
                    Message(role="user", content="Diga: funcionando"),
                ],
                client=client,
            )
        except ProviderError as exc:
            return {"ok": False, "error": str(exc)}
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            return {"ok": False, "error": f"Não foi possível conectar: {exc}"}

    return {
        "ok": True,
        "reply": completion.text.strip()[:120],
        "input_tokens": completion.usage.input_tokens,
        "output_tokens": completion.usage.output_tokens,
        "plan": account.get("plan", ""),
    }


@router.get("/providers/{provider_id}/models")
async def list_provider_models(provider_id: str) -> dict[str, Any]:
    settings = get_settings_store().load()
    provider, _ = _resolve_provider(settings, provider_id)
    return {"models": await _list_models(provider)}


@router.post("/providers/models")
async def list_draft_models(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Lista os modelos com o que está no formulário, antes de salvar.

    Espera {"kind", "base_url", "api_key", "provider_id"}. Sem api_key, vale a
    chave guardada do provider_id (editando um provedor) ou a da variável de
    ambiente do serviço.
    """
    settings = get_settings_store().load()
    kind = str(payload.get("kind") or "")
    api_key = str(payload.get("api_key") or "")
    if not api_key and payload.get("provider_id"):
        saved = settings.get_provider(str(payload["provider_id"]))
        # A chave guardada só serve para o mesmo serviço.
        if saved is not None and saved.kind == kind:
            api_key = saved.api_key
    draft = ProviderProfile(
        id="", label="", kind=kind, base_url=str(payload.get("base_url") or ""), api_key=api_key
    )
    try:
        provider = build_provider(
            ProviderConfig(kind=kind, api_key=settings.resolved_key(draft), base_url=draft.base_url)
        )
    except ProviderError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"models": await _list_models(provider)}


async def _list_models(provider) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(follow_redirects=True) as client:
        try:
            models = await provider.list_models(client=client)
        except ProviderError as exc:
            raise HTTPException(502, str(exc)) from exc
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise HTTPException(502, f"Não foi possível conectar: {exc}") from exc
    return [model.to_dict() for model in models]


# --------------------------------------------------------------------------
# Tradução
# --------------------------------------------------------------------------


@router.post("/projects/{project_id}/translate")
async def start_translation(
    project_id: str, payload: dict[str, Any] = Body(default={})
) -> dict[str, Any]:
    """Dispara a tradução em segundo plano e devolve o id da tarefa.

    Por padrão traduz só o que ainda não foi traduzido, ou cuja tradução ficou
    desatualizada porque o original mudou (meta.stale), para que retomar um
    trabalho interrompido não gaste tokens de novo. retranslate=true refaz tudo.
    """
    project_store = get_store()
    settings = get_settings_store().load()

    try:
        document = await asyncio.to_thread(project_store.load_document, project_id)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(404, "Projeto não encontrado") from exc

    # O que o livro guardou na importação para tradução vale antes das
    # preferências gerais; o que vem no pedido vale antes dos dois.
    meta = project_store.get_meta(project_id)
    own = meta.translation if meta else {}
    provider_id = payload.get("provider_id")
    # Um provedor escolhido na importação e apagado depois cai no ativo.
    if not provider_id and own.get("provider_id") and settings.get_provider(own["provider_id"]):
        provider_id = own.get("provider_id")
    provider, profile = _resolve_provider(settings, provider_id)

    retranslate = bool(payload.get("retranslate"))
    chapter_ids = payload.get("chapter_ids") or []
    # Frase a frase: a tradução sai alinhada, uma por frase.
    aligned = own.get("layout") == "sentence"
    # "Traduzir alinhado": refaz também o que já está traduzido mas não está
    # frase a frase. Traduções feitas à mão (meta.edited) só com include_edited.
    align = bool(payload.get("align"))
    include_edited = bool(payload.get("include_edited"))
    if align and not aligned:
        raise HTTPException(400, "Escolha o formato frase a frase antes de traduzir alinhado.")

    candidates = []
    for chapter in document.chapters:
        if chapter_ids and chapter.id not in chapter_ids:
            continue
        for block in chapter.blocks:
            if block.kind not in TRANSLATABLE:
                continue
            if not block.text.strip():
                continue
            pending = retranslate or not block.translated or block.meta.get("stale")
            unaligned = (
                align
                and not is_aligned(block.text, block.translated, block.meta.get("sentences"))
                and (include_edited or not block.meta.get("edited"))
            )
            if not (pending or unaligned):
                continue
            candidates.append(block)

    if not candidates:
        return {"job": None, "message": "Nada a traduzir: tudo já está traduzido."}

    # O glossário do pedido substitui o salvo; sem ele, usa o das preferências.
    glossary = payload.get("glossary")
    if glossary is None:
        glossary = settings.glossary
    if not isinstance(glossary, dict):
        raise HTTPException(400, "Glossário deve ser um objeto de pares termo/tradução")

    translation_settings = TranslationSettings(
        source_language=str(
            payload.get("source_language") or own.get("source_language") or settings.source_language
        ),
        target_language=str(
            payload.get("target_language") or own.get("target_language") or settings.target_language
        ),
        glossary={str(k): str(v) for k, v in glossary.items()},
        style_notes=str(payload.get("style_notes") or settings.style_notes),
        batch_chars=int(payload.get("batch_chars") or settings.batch_chars),
        context_blocks=int(
            payload.get("context_blocks")
            if payload.get("context_blocks") is not None
            else settings.context_blocks
        ),
        concurrency=int(payload.get("concurrency") or settings.concurrency),
        aligned=aligned,
        source_code=document.source_language,
    )

    job_id = uuid.uuid4().hex[:12]
    try:
        job = registry.create(job_id, project_id, total=len(candidates))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    # A cópia em `document` só serve para a tradução escrever. Ela nunca é
    # gravada inteira: o usuário pode editar, dividir capítulos ou renomear o
    # livro enquanto a tarefa roda, e isso está só no disco.
    initial = {block.id: block.translated for block in candidates}
    written: dict[str, str | None] = {}
    # Na cópia, None quer dizer "a tarefa ainda não chegou aqui", mesmo num
    # bloco que já tinha tradução (desatualizada, ou retranslate). A recusa de
    # uma tarefa anterior também sai: só conta a desta.
    for block in candidates:
        block.translated = None
        block.meta.pop("refused", None)
        block.meta.pop("sentences", None)
        block.meta.pop("align_failed", None)

    def persist() -> None:
        project_store.update(
            project_id,
            lambda current: _apply_translations(current, candidates, initial, written),
        )

    async def run() -> None:
        saved_counter = {"last": 0}

        async def on_progress(progress: Progress) -> None:
            job.progress = progress
            # Grava a cada ~20 blocos para não perder trabalho sem martelar o disco.
            if progress.done - saved_counter["last"] >= 20:
                saved_counter["last"] = progress.done
                try:
                    await asyncio.to_thread(persist)
                except FileNotFoundError:
                    log.info("Projeto %s apagado durante a tradução", project_id)
                    job.request_stop()

        status = "error"
        try:
            async with Translator(provider, translation_settings) as translator:
                await translator.translate_blocks(
                    candidates,
                    on_progress=on_progress,
                    should_stop=lambda: job.should_stop,
                )
            status = "stopped" if job.should_stop else "done"
        except ProviderError as exc:
            job.error = str(exc)
            log.error("Tradução falhou no projeto %s: %s", project_id, exc)
        except asyncio.CancelledError:
            status = "stopped"
            raise
        except Exception as exc:  # noqa: BLE001
            job.error = f"Erro inesperado: {exc}"
            log.exception("Tradução falhou no projeto %s", project_id)
        finally:
            import time

            try:
                await asyncio.to_thread(persist)
            except FileNotFoundError:
                log.info("Projeto %s apagado durante a tradução", project_id)
            # Só depois de gravar: quem vê a tarefa terminada e recarrega o
            # projeto (o frontend faz isso) precisa encontrar tudo no disco.
            job.finished_at = time.time()
            job.status = status

    job._task = asyncio.create_task(run())

    return {
        "job": job.to_dict(),
        "provider": profile.label,
        "model": profile.model,
    }


# Formatos do livro traduzido que se escolhem por livro: só a tradução, o
# bilíngue parágrafo a parágrafo e o frase a frase (core/epub_write.LAYOUTS,
# menos o original). O frase a frase muda também a tradução: alinhada.
BOOK_LAYOUTS = ("translated", "paragraph", "sentence")


@router.get("/projects/{project_id}/alignment")
async def book_alignment(project_id: str) -> dict[str, Any]:
    """Quantos parágrafos traduzidos estão frase a frase.

    `unaligned` são os traduzidos sem frases (traduzidos antes de o livro
    passar a frase a frase, ou que não alinharam: `failed`); `edited`, quantos
    destes foram traduzidos à mão, que o "Traduzir alinhado" só refaz se o
    usuário confirmar.
    """
    try:
        document = await asyncio.to_thread(get_store().load_document, project_id)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(404, "Projeto não encontrado") from exc
    counts = {"translated": 0, "aligned": 0, "unaligned": 0, "edited": 0, "failed": 0}
    for block in document.all_blocks():
        if block.kind not in TRANSLATABLE or not block.text.strip() or not block.translated:
            continue
        counts["translated"] += 1
        if is_aligned(block.text, block.translated, block.meta.get("sentences")):
            counts["aligned"] += 1
            continue
        counts["unaligned"] += 1
        counts["edited"] += bool(block.meta.get("edited"))
        counts["failed"] += bool(block.meta.get("align_failed"))
    return counts


@router.put("/projects/{project_id}/translation")
async def set_book_translation(
    project_id: str, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    """Escolhe os idiomas e o provedor da tradução deste livro.

    Espera {"source_language": "en", "target_language": "pt-BR",
    "provider_id": "...", "layout": "paragraph"}, com os códigos de
    core/importer.LANGUAGES. Um provider_id vazio volta a seguir o provedor
    ativo nas configurações. Os códigos vão para o documento (o EPUB usa), os
    nomes para o pedido ao modelo. `layout` é o formato do livro traduzido
    (BOOK_LAYOUTS); ausente, fica o que estava.
    """
    source = str(payload.get("source_language") or "")
    target = str(payload.get("target_language") or "")
    provider_id = str(payload.get("provider_id") or "")
    layout = payload.get("layout")
    if layout is not None and layout not in BOOK_LAYOUTS:
        raise HTTPException(400, f"Formato do livro traduzido desconhecido: {layout}")
    for code in (source, target):
        if code not in LANGUAGES:
            raise HTTPException(400, f"Idioma desconhecido: {code or '(vazio)'}")
    if provider_id and get_settings_store().load().get_provider(provider_id) is None:
        raise HTTPException(400, "Provedor não encontrado. Ele pode ter sido apagado.")

    store = get_store()

    def change_document(document: Document) -> None:
        document.source_language = source
        document.language = target

    def change_meta(meta: ProjectMeta) -> None:
        kept = layout or meta.translation.get("layout") or "translated"
        meta.translation = {
            "source_language": LANGUAGES[source],
            "target_language": LANGUAGES[target],
            **({"provider_id": provider_id} if provider_id else {}),
            # Só a tradução é o padrão e não fica gravado, como sempre foi.
            **({"layout": kept} if kept != "translated" else {}),
        }

    try:
        await asyncio.to_thread(store.update, project_id, change_document)
        meta = await asyncio.to_thread(store.update_meta, project_id, change_meta)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(404, "Projeto não encontrado") from exc
    return {"project": meta.to_dict()}


@router.get("/jobs/{job_id}")
async def job_status(job_id: str) -> dict[str, Any]:
    job = registry.get(job_id)
    if job is None:
        raise HTTPException(404, "Tarefa não encontrada")
    return {"job": job.to_dict()}


@router.get("/projects/{project_id}/job")
async def project_job(project_id: str) -> dict[str, Any]:
    """A tarefa mais recente do projeto, para a interface se reconectar."""
    job = registry.for_project(project_id)
    return {"job": job.to_dict() if job else None}


@router.post("/jobs/{job_id}/stop")
async def stop_job(job_id: str) -> dict[str, Any]:
    job = registry.get(job_id)
    if job is None:
        raise HTTPException(404, "Tarefa não encontrada")
    job.request_stop()
    return {"job": job.to_dict()}


# --------------------------------------------------------------------------


def _apply_translations(
    document: Document,
    translated_blocks: list[Block],
    initial: dict[str, str | None],
    written: dict[str, str | None],
) -> None:
    """Copia para `document` as traduções novas da tarefa, bloco a bloco.

    Um bloco só é tocado se, no disco, ele ainda tem o valor de quando a tarefa
    começou ou o que a própria tarefa gravou antes. Qualquer outro valor é uma
    edição do usuário feita durante a tradução, e a edição vence. Blocos que
    sumiram (capítulo apagado, por exemplo) são ignorados.

    Um bloco que o modelo recusou fica com a tradução que tinha, e a recusa
    vai para meta.refused.
    """
    on_disk = document.block_index()
    for block in translated_blocks:
        refusal = block.meta.get("refused")
        if block.translated is None and not refusal:
            continue  # a tarefa ainda não traduziu este bloco
        target = on_disk.get(block.id)
        if target is None:
            continue
        if target.translated not in (initial[block.id], written.get(block.id)):
            continue
        if block.translated is None:
            target.meta["refused"] = refusal
            continue
        target.translated = block.translated
        target.meta.pop("refused", None)
        written[block.id] = block.translated
        # As frases da tradução nova (frase a frase), ou nenhuma.
        for key in ("sentences", "align_failed"):
            if key in block.meta:
                target.meta[key] = block.meta[key]
            else:
                target.meta.pop(key, None)
        # Atualizada, se traduziu o original que está lá. Se o usuário mudou o
        # original durante a tarefa, a tradução já nasce desatualizada.
        if target.text == block.text:
            target.meta.pop("stale", None)
        else:
            target.meta["stale"] = True


def _resolve_provider(settings: Settings, provider_id: str | None):
    profile = settings.get_provider(provider_id)
    if profile is None:
        raise HTTPException(
            400, "Nenhum provedor de IA configurado. Adicione um nas configurações."
        )
    if not profile.model:
        raise HTTPException(400, f"O provedor '{profile.label}' está sem modelo definido")

    config = ProviderConfig(
        kind=profile.kind,
        api_key=settings.resolved_key(profile),
        base_url=profile.base_url,
        model=profile.model,
        temperature=profile.temperature,
        max_tokens=profile.max_tokens,
    )
    try:
        return build_provider(config), profile
    except ProviderError as exc:
        raise HTTPException(400, str(exc)) from exc
