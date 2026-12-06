"""Implementações concretas dos provedores de IA.

Quatro formatos de API cobrem praticamente tudo que existe hoje:

  openai_compat  OpenAI, OpenRouter, Groq, DeepSeek, Together, LM Studio,
                 vLLM e qualquer endpoint que fale o dialeto /chat/completions
  anthropic      API da Anthropic (formato /v1/messages)
  google         Gemini (formato :generateContent)
  ollama         Ollama local, que fala openai_compat mas lista modelos à parte

Nenhuma chave é enviada para lugar nenhum além do endpoint do próprio provedor.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from ..config import data_root
from .base import (
    Completion,
    Message,
    ModelInfo,
    PlanLimitError,
    Provider,
    ProviderConfig,
    ProviderError,
    Usage,
    classify_status,
    extract_error_message,
    newest_first,
)

# Servidores locais, rodando no computador. Instalado nele, é localhost. No
# container, "localhost" é o próprio container: o Dockerfile define as
# variáveis com host.docker.internal, que é o computador.
OLLAMA_URL = os.environ.get("INTERLINEAR_OLLAMA_URL", "http://localhost:11434/v1")
LMSTUDIO_URL = os.environ.get("INTERLINEAR_LMSTUDIO_URL", "http://localhost:1234/v1")

# Modelos que não geram texto de conversa e só poluem o seletor: embeddings,
# áudio, imagem, moderação e os antigos de completar texto.
_NOT_TEXT = re.compile(
    r"embed|tts|whisper|transcri|dall-e|image|moderation|realtime|audio|sora"
    r"|\b(?:babbage|davinci)",
    re.IGNORECASE,
)


def _epoch(value: Any) -> float:
    """Data de lançamento como época: aceita número ou texto ISO 8601."""
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0
    return 0.0


# --------------------------------------------------------------------------
# Dialeto OpenAI
# --------------------------------------------------------------------------


class OpenAICompatProvider(Provider):
    """Qualquer endpoint compatível com /v1/chat/completions."""

    default_base_url = "https://api.openai.com/v1"

    @property
    def base_url(self) -> str:
        return (self.config.base_url or self.default_base_url).rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        headers.update(self.config.extra_headers)
        return headers

    async def complete(self, messages: list[Message], *, client: httpx.AsyncClient) -> Completion:
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": [{"role": m.role, "content": _openai_content(m)} for m in messages],
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
            "stream": False,
        }

        response = await client.post(
            f"{self.base_url}/chat/completions",
            headers=self._headers(),
            json=payload,
            timeout=self.config.timeout,
        )

        if response.status_code >= 400:
            raise ProviderError(
                _error_text(response),
                status=response.status_code,
                retryable=classify_status(response.status_code),
            )

        data = response.json()
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Resposta em formato inesperado: {data}") from exc

        usage_data = data.get("usage") or {}
        usage = Usage(
            input_tokens=int(usage_data.get("prompt_tokens") or 0),
            output_tokens=int(usage_data.get("completion_tokens") or 0),
        )
        return Completion(text=text, usage=usage)

    async def list_models(self, *, client: httpx.AsyncClient) -> list[str]:
        response = await client.get(
            f"{self.base_url}/models", headers=self._headers(), timeout=30.0
        )
        if response.status_code >= 400:
            raise ProviderError(_error_text(response), status=response.status_code)

        data = response.json()
        items = data.get("data") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return []
        return newest_first(
            [
                ModelInfo(
                    id=str(item["id"]),
                    name=str(item.get("name") or ""),  # OpenRouter dá o nome
                    created=_epoch(item.get("created")),
                )
                for item in items
                if isinstance(item, dict)
                and item.get("id")
                and not _NOT_TEXT.search(str(item["id"]))
            ]
        )


class OllamaProvider(OpenAICompatProvider):
    """Ollama local. Completa pelo endpoint compatível, lista pelo nativo."""

    default_base_url = OLLAMA_URL

    async def list_models(self, *, client: httpx.AsyncClient) -> list[ModelInfo]:
        root = self.base_url.removesuffix("/v1")
        response = await client.get(f"{root}/api/tags", timeout=30.0)
        if response.status_code >= 400:
            raise ProviderError(_error_text(response), status=response.status_code)
        models = response.json().get("models", [])
        # A data aqui é a do download, não a do lançamento: a ordem fica alfabética.
        return sorted(
            (
                ModelInfo(id=str(m["name"]), note=_ollama_note(m))
                for m in models
                if isinstance(m, dict) and m.get("name") and not _NOT_TEXT.search(str(m["name"]))
            ),
            key=lambda m: m.id,
        )


def _ollama_note(model: dict[str, Any]) -> str:
    details = model.get("details") if isinstance(model.get("details"), dict) else {}
    parts = [str(details.get("parameter_size") or "")]
    size = model.get("size")
    if isinstance(size, (int, float)) and size > 0:
        parts.append(f"{size / 1e9:.1f} GB")
    return " · ".join(p for p in parts if p)


class LMStudioProvider(OpenAICompatProvider):
    """LM Studio expõe o servidor local em /v1 sem exigir chave."""

    default_base_url = LMSTUDIO_URL


# --------------------------------------------------------------------------
# Anthropic
# --------------------------------------------------------------------------


class AnthropicProvider(Provider):
    """API da Anthropic. O prompt de sistema vai num campo próprio."""

    default_base_url = "https://api.anthropic.com/v1"
    api_version = "2023-06-01"

    @property
    def base_url(self) -> str:
        return (self.config.base_url or self.default_base_url).rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.config.api_key,
            "anthropic-version": self.api_version,
        }
        headers.update(self.config.extra_headers)
        return headers

    async def complete(self, messages: list[Message], *, client: httpx.AsyncClient) -> Completion:
        system_parts = [m.content for m in messages if m.role == "system"]
        turns = [
            {"role": m.role, "content": _anthropic_content(m)}
            for m in messages
            if m.role in ("user", "assistant")
        ]

        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": turns,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)

        response = await client.post(
            f"{self.base_url}/messages",
            headers=self._headers(),
            json=payload,
            timeout=self.config.timeout,
        )

        if response.status_code >= 400:
            raise ProviderError(
                _error_text(response),
                status=response.status_code,
                retryable=classify_status(response.status_code),
            )

        data = response.json()
        blocks = data.get("content") or []
        text = "".join(
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        )

        usage_data = data.get("usage") or {}
        usage = Usage(
            input_tokens=int(usage_data.get("input_tokens") or 0),
            output_tokens=int(usage_data.get("output_tokens") or 0),
        )
        return Completion(text=text, usage=usage)

    async def list_models(self, *, client: httpx.AsyncClient) -> list[str]:
        response = await client.get(
            f"{self.base_url}/models", headers=self._headers(), timeout=30.0
        )
        if response.status_code >= 400:
            raise ProviderError(_error_text(response), status=response.status_code)
        data = response.json().get("data", [])
        return newest_first(
            [
                ModelInfo(
                    id=str(m["id"]),
                    name=str(m.get("display_name") or ""),
                    created=_epoch(m.get("created_at")),
                )
                for m in data
                if isinstance(m, dict) and m.get("id")
            ]
        )


# --------------------------------------------------------------------------
# Google Gemini
# --------------------------------------------------------------------------


class GoogleProvider(Provider):
    """Gemini. A chave vai como parâmetro de consulta e o formato é próprio."""

    default_base_url = "https://generativelanguage.googleapis.com/v1beta"

    @property
    def base_url(self) -> str:
        return (self.config.base_url or self.default_base_url).rstrip("/")

    async def complete(self, messages: list[Message], *, client: httpx.AsyncClient) -> Completion:
        system_parts = [m.content for m in messages if m.role == "system"]
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": _google_parts(m),
            }
            for m in messages
            if m.role in ("user", "assistant")
        ]

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": self.config.temperature,
                "maxOutputTokens": self.config.max_tokens,
            },
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

        model = self.config.model.removeprefix("models/")
        response = await client.post(
            f"{self.base_url}/models/{model}:generateContent",
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.config.api_key,
                **self.config.extra_headers,
            },
            json=payload,
            timeout=self.config.timeout,
        )

        if response.status_code >= 400:
            raise ProviderError(
                _error_text(response),
                status=response.status_code,
                retryable=classify_status(response.status_code),
            )

        data = response.json()
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason")
            raise ProviderError(
                f"Resposta vazia do Gemini{f' (bloqueada: {reason})' if reason else ''}"
            )

        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))

        usage_data = data.get("usageMetadata") or {}
        usage = Usage(
            input_tokens=int(usage_data.get("promptTokenCount") or 0),
            output_tokens=int(usage_data.get("candidatesTokenCount") or 0),
        )
        return Completion(text=text, usage=usage)

    async def list_models(self, *, client: httpx.AsyncClient) -> list[str]:
        response = await client.get(
            f"{self.base_url}/models",
            headers={"x-goog-api-key": self.config.api_key},
            timeout=30.0,
        )
        if response.status_code >= 400:
            raise ProviderError(_error_text(response), status=response.status_code)

        models = response.json().get("models", [])
        return sorted(
            (
                ModelInfo(
                    id=str(m.get("name", "")).removeprefix("models/"),
                    name=str(m.get("displayName") or ""),
                )
                for m in models
                if isinstance(m, dict)
                and "generateContent" in (m.get("supportedGenerationMethods") or [])
                and not _NOT_TEXT.search(str(m.get("name", "")))
            ),
            key=lambda m: m.id,
        )


# --------------------------------------------------------------------------
# Claude pela assinatura (Claude Code)
# --------------------------------------------------------------------------


# Modelos aceitos pelo Claude Code como apelido do mais recente de cada linha.
CLAUDE_CLI_MODELS = [
    ModelInfo("haiku", "Haiku", note="O mais rápido; gasta menos do limite do plano."),
    ModelInfo("sonnet", "Sonnet", note="Equilíbrio entre qualidade e limite. O padrão."),
    ModelInfo("opus", "Opus", note="A melhor tradução; gasta o limite bem mais rápido."),
]

_RESET_EPOCH = re.compile(r"\|\s*(\d{10})\b")
_RESET_CLOCK = re.compile(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)", re.I)
_LIMIT_WORDS = ("usage limit", "limit reached", "limit will reset", "out of extra usage")
_LOGIN_WORDS = ("/login", "not logged in", "invalid api key", "please log in")


def claude_path() -> str | None:
    return shutil.which("claude")


def in_container() -> bool:
    """O Dockerfile marca o ambiente. Lá o login é feito pelo Docker Desktop."""
    return os.environ.get("INTERLINEAR_IN_CONTAINER") == "1"


def claude_config_dir() -> Path:
    """Onde o Claude Code do Interlinear guarda o login.

    No container, o volume /claude (CLAUDE_CONFIG_DIR do Dockerfile). Fora
    dele, uma pasta dentro da pasta de dados do Interlinear, **sempre**: nem o
    CLAUDE_CONFIG_DIR que a pessoa tenha no ambiente vale, porque com ele o
    Interlinear usaria a conta do Claude Code dela sem ela escolher. No macOS o
    Claude Code guarda a credencial no Keychain com uma entrada por pasta, então
    sair aqui não desloga o `claude` de sempre
    (docs-local/instalacao-sem-docker-teste-keychain.md).
    """
    if in_container():
        return Path(os.environ.get("CLAUDE_CONFIG_DIR") or "/claude")
    return data_root() / "claude"


# Variáveis que fariam o Claude Code entrar por outro caminho que não o login
# do Interlinear: chave de API (cobrada por token) ou o token de outra conta.
_CLAUDE_FOREIGN_AUTH = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")


def claude_env() -> dict[str, str]:
    """O ambiente de todo processo do Claude Code que o Interlinear roda."""
    folder = claude_config_dir()
    if not in_container():
        # Só o dono lê: a pasta guarda os dados da conta (no Linux e no
        # Windows, também a credencial).
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = {key: value for key, value in os.environ.items() if key not in _CLAUDE_FOREIGN_AUTH}
    env["CLAUDE_CONFIG_DIR"] = str(folder)
    return env


def claude_login_command(*, relogin: bool = False, platform: str | None = None) -> str:
    """O comando para entrar pelo terminal, com a pasta de login certa.

    No container basta `claude auth login`: a variável já vem da imagem. Fora,
    o comando leva o CLAUDE_CONFIG_DIR do Interlinear, na sintaxe do terminal
    de cada sistema (PowerShell no Windows).
    """
    steps = ["claude auth logout", "claude auth login"] if relogin else ["claude auth login"]
    if in_container():
        return " && ".join(steps)
    folder = str(claude_config_dir())
    if (platform or sys.platform) == "win32":
        quoted = "'" + folder.replace("'", "''") + "'"
        return f"$env:CLAUDE_CONFIG_DIR = {quoted}; " + "; ".join(steps)
    prefix = f"CLAUDE_CONFIG_DIR={shlex.quote(folder)}"
    return " && ".join(f"{prefix} {step}" for step in steps)


def claude_login_hint() -> str:
    if in_container():
        return (
            "No Docker Desktop, abra o container interlinear, aba Exec, e rode "
            "`claude auth login` (ou, no terminal, `docker exec -it interlinear "
            "claude auth login`)."
        )
    return (
        "Em Configurações, no painel do Claude pela assinatura, clique em "
        '"Entrar com a conta Claude".'
    )


def claude_executable() -> str:
    """O caminho do Claude Code, ou um erro que diz como instalar."""
    path = claude_path()
    if path is None:
        raise ProviderError(
            "Esta imagem do Interlinear foi construída sem o Claude Code. Reconstrua "
            "com INTERLINEAR_WITH_CLAUDE=1 (veja docs/provedores.md)."
            if in_container()
            else "O Claude Code não está instalado nesta máquina. Instale pelo site "
            "oficial (claude.com/claude-code) e entre com a sua conta pelo Interlinear.",
            fatal=True,
        )
    return path


class ClaudeCliProvider(Provider):
    """Claude pela assinatura (Pro/Max), sem chave de API. Experimental.

    Não fala com a API: roda o Claude Code oficial, instalado e logado pelo
    próprio usuário, em modo não interativo (`claude -p`), e lê a resposta.
    O Interlinear nunca vê nem guarda o token do login; a Anthropic proíbe
    que terceiros façam isso. Veja docs/provedores.md antes de usar: o uso sai
    dos limites do plano, e as regras da Anthropic para uso programático da
    assinatura mudaram várias vezes.

    Cada chamada roda isolada: sem ferramentas, sem as configurações, hooks,
    servidores MCP e skills do usuário, numa pasta vazia, e com o nosso prompt
    no lugar do prompt do Claude Code. ANTHROPIC_API_KEY sai do ambiente para
    a CLI não cair na cobrança por token, e o login é sempre o do Interlinear
    (`claude_config_dir`), nunca o do Claude Code que a pessoa usa no dia a dia.
    """

    def __init__(self, config: ProviderConfig) -> None:
        super().__init__(config)
        self._checked_account = False

    @property
    def model(self) -> str:
        return self.config.model or "sonnet"

    def _executable(self) -> str:
        return claude_executable()

    @staticmethod
    def _env() -> dict[str, str]:
        return claude_env()

    async def _run(
        self, args: list[str], stdin: str = "", timeout: float = 30.0
    ) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory(prefix="interlinear-claude-") as folder:
            process = await asyncio.create_subprocess_exec(
                self._executable(),
                *args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=folder,  # sem CLAUDE.md de projeto nenhum
                env=self._env(),
            )
            try:
                out, err = await asyncio.wait_for(
                    process.communicate(stdin.encode()), timeout=timeout
                )
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                raise ProviderError(
                    f"O Claude Code não respondeu em {timeout:.0f}s", retryable=True
                ) from None
        return process.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")

    async def logout(self) -> None:
        """`claude auth logout` na pasta do Interlinear: só este login sai."""
        code, out, err = await self._run(["auth", "logout"])
        if code != 0:
            raise ProviderError(f"Claude Code: {(err or out).strip()[:300]}", fatal=True)

    async def auth_status(self) -> dict[str, Any]:
        """O `claude auth status`: logado ou não, forma de login, plano. Sem token."""
        code, out, err = await self._run(["auth", "status"])
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            data = {}
        if not isinstance(data, dict) or (code != 0 and not data):
            raise ProviderError(f"Claude Code: {(err or out).strip()[:300]}", fatal=True)
        return data

    async def account(self) -> dict[str, Any]:
        """A conta em que o Claude Code está logado: plano e forma de login."""
        data = await self.auth_status()
        if not data.get("loggedIn"):
            raise ProviderError(f"O Claude Code não está logado. {claude_login_hint()}", fatal=True)
        if data.get("authMethod") != "claude.ai":
            raise ProviderError(
                "O Claude Code está entrando com chave de API, não com a assinatura. "
                "Para usar a chave, cadastre o provedor Anthropic; para usar a "
                f"assinatura, saia (`claude auth logout`) e entre de novo. {claude_login_hint()}",
                fatal=True,
            )
        return {"plan": data.get("subscriptionType") or "", "method": data.get("authMethod")}

    async def complete(self, messages: list[Message], *, client: httpx.AsyncClient) -> Completion:
        # Uma vez por tarefa: a conta não muda no meio de um livro.
        if not self._checked_account:
            await self.account()
            self._checked_account = True

        system = "\n\n".join(m.content for m in messages if m.role == "system")
        prompt = "\n\n".join(m.content for m in messages if m.role != "system")
        images = [image for m in messages if m.role != "system" for image in m.images_b64()]
        if images:
            # Com imagem, a mensagem vai em blocos, como na API: o Claude Code
            # roda sem ferramentas e não abriria um arquivo de imagem.
            formats = [
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
                "--verbose",
            ]
            stdin = json.dumps(_cli_user_message(prompt, images)) + "\n"
        else:
            formats = ["--output-format", "json"]
            stdin = prompt
        code, out, err = await self._run(
            [
                "-p",
                *formats,
                "--model",
                self.model,
                "--system-prompt",
                system,
                "--tools",
                "",
                "--setting-sources",
                "",
                "--strict-mcp-config",
                "--disable-slash-commands",
                "--no-session-persistence",
            ],
            stdin=stdin,
            timeout=self.config.timeout,
        )

        data = _cli_result(out) if images else _json_or_none(out)
        if not isinstance(data, dict):
            raise _cli_error((err or out).strip() or f"Claude Code saiu com código {code}")
        if data.get("is_error") or data.get("subtype") != "success":
            raise _cli_error(
                str(data.get("result") or err or data.get("subtype")),
                status=data.get("api_error_status"),
            )

        usage = data.get("usage") or {}
        return Completion(
            text=str(data.get("result") or ""),
            usage=Usage(
                input_tokens=int(usage.get("input_tokens") or 0)
                + int(usage.get("cache_read_input_tokens") or 0)
                + int(usage.get("cache_creation_input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
            ),
        )

    async def list_models(self, *, client: httpx.AsyncClient) -> list[ModelInfo]:
        return list(CLAUDE_CLI_MODELS)


def _json_or_none(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _cli_result(stream: str) -> Any:
    """No stream-json, a resposta final é a linha com "type": "result"."""
    for line in reversed(stream.splitlines()):
        data = _json_or_none(line)
        if isinstance(data, dict) and data.get("type") == "result":
            return data
    return None


def _cli_user_message(prompt: str, images: list[str]) -> dict[str, Any]:
    return {
        "type": "user",
        "message": {
            "role": "user",
            "content": [
                *(
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": image},
                    }
                    for image in images
                ),
                {"type": "text", "text": prompt},
            ],
        },
    }


# -- imagens no formato de cada API -----------------------------------------
# Sem imagens, o conteúdo continua sendo a string de sempre.


def _openai_content(message: Message) -> Any:
    if not message.images:
        return message.content
    return [
        {"type": "text", "text": message.content},
        *(
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image}"}}
            for image in message.images_b64()
        ),
    ]


def _anthropic_content(message: Message) -> Any:
    if not message.images:
        return message.content
    return [
        *(
            {
                "type": "image",
                "source": {"type": "base64", "media_type": "image/png", "data": image},
            }
            for image in message.images_b64()
        ),
        {"type": "text", "text": message.content},
    ]


def _google_parts(message: Message) -> list[dict[str, Any]]:
    return [
        *(
            {"inline_data": {"mime_type": "image/png", "data": image}}
            for image in message.images_b64()
        ),
        {"text": message.content},
    ]


def _cli_error(message: str, *, status: Any = None) -> ProviderError:
    """Traduz a mensagem de erro do Claude Code no erro certo para o tradutor."""
    lowered = message.lower()
    if any(word in lowered for word in _LIMIT_WORDS):
        return PlanLimitError(f"Limite do plano: {message[:300]}", resets_at=_reset_time(message))
    if any(word in lowered for word in _LOGIN_WORDS):
        return ProviderError(f"O Claude Code não está logado. {claude_login_hint()}", fatal=True)
    code = int(status) if isinstance(status, int) or str(status).isdigit() else None
    return ProviderError(
        f"Claude Code: {message[:300]}",
        status=code,
        retryable=code is None or classify_status(code),
    )


def _reset_time(message: str, now: float | None = None) -> float | None:
    """Quando o limite renova, pelo texto do Claude Code. None se não disser.

    Aceita o formato antigo ("…|1731430800") e o horário ("resets 3pm",
    "resets at 3:30pm"), tomado como hora local da próxima ocorrência.
    """
    if match := _RESET_EPOCH.search(message):
        return float(match.group(1))
    if match := _RESET_CLOCK.search(message):
        hour = int(match.group(1)) % 12 + (12 if match.group(3).lower() == "pm" else 0)
        minute = int(match.group(2) or 0)
        current = datetime.fromtimestamp(now if now is not None else time.time())
        target = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= current:
            target += timedelta(days=1)
        return target.timestamp()
    return None


# --------------------------------------------------------------------------
# Entrar: abrir o Claude Code numa janela de terminal do usuário
# --------------------------------------------------------------------------

# Emuladores de terminal conhecidos, com o jeito de cada um receber o comando.
_LINUX_TERMINALS: list[tuple[str, list[str]]] = [
    ("x-terminal-emulator", ["-e"]),
    ("gnome-terminal", ["--"]),
    ("konsole", ["-e"]),
    ("xfce4-terminal", ["-e"]),
    ("kitty", []),
    ("alacritty", ["-e"]),
    ("xterm", ["-e"]),
]

# Dois cliques no botão não devem encher a tela de janelas.
_LOGIN_COOLDOWN = 3.0
_login_opened_at = 0.0


def terminal_launcher() -> list[str] | None:
    """Começo do comando que abre uma janela de terminal, ou None se não houver.

    Dentro do container não existe janela para abrir: ele não alcança a área de
    trabalho de quem está usando. Lá o caminho continua sendo o Exec.
    """
    if in_container():
        return None
    if sys.platform == "darwin":
        return ["open", "-a", "Terminal"]
    if sys.platform == "win32":
        # O primeiro argumento do `start` é o título da janela.
        return ["cmd", "/c", "start", "Entrar no Claude"]
    for name, prefix in _LINUX_TERMINALS:
        if path := shutil.which(name):
            return [path, *prefix]
    return None


def _write_login_script(claude: str, *, relogin: bool) -> Path:
    """Grava o script que a janela de terminal vai rodar.

    É um script, e não o comando direto, por três motivos: o caminho do Claude
    Code pode ter espaço, o `open` do macOS não repassa argumentos, e a janela
    precisa ficar aberta depois do login para a pessoa ler o resultado.

    Nada aqui vem do navegador: os dados variáveis são o caminho do próprio
    Claude Code, achado no PATH, e a pasta de login do Interlinear.
    """
    folder = data_root()
    folder.mkdir(parents=True, exist_ok=True)
    config = str(claude_config_dir())

    if sys.platform == "win32":
        # chcp 65001: a pasta de dados pode ter acento (nome do usuário), e o
        # console do Windows lê o .bat na página de código dele. O texto fixo
        # fica sem acento pelo mesmo motivo.
        script = folder / "entrar-no-claude.bat"
        script.write_text(
            "@echo off\r\n"
            "chcp 65001 >nul\r\n"
            "rem Gerado pelo Interlinear para abrir o login do Claude Code.\r\n"
            "rem Quem pede e recebe o codigo e o Claude Code, pelo fluxo da\r\n"
            "rem Anthropic: o Interlinear nao ve nada disso.\r\n"
            f'set "CLAUDE_CONFIG_DIR={config}"\r\n'
            + (f'"{claude}" auth logout\r\n' if relogin else "")
            + f'"{claude}" auth login\r\n'
            "echo.\r\n"
            "pause\r\n",
            encoding="utf-8",
        )
    else:
        script = folder / "entrar-no-claude.command"
        quoted = shlex.quote(claude)
        script.write_text(
            "#!/bin/sh\n"
            "# Gerado pelo Interlinear para abrir o login do Claude Code.\n"
            "# Quem pede e recebe o código é o Claude Code, pelo fluxo da\n"
            "# Anthropic: o Interlinear não vê nada disso. O login fica na pasta\n"
            "# do Interlinear, separado do Claude Code que você usa no terminal.\n"
            f"CLAUDE_CONFIG_DIR={shlex.quote(config)}\n"
            "export CLAUDE_CONFIG_DIR\n"
            "unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_OAUTH_TOKEN\n"
            + (f"{quoted} auth logout\n" if relogin else "")
            + f"{quoted} auth login\n"
            'printf "\\n--- Pronto. Pode fechar esta janela. ---\\n"\n'
            "read -r _\n",
            encoding="utf-8",
        )

    script.chmod(0o700)
    return script


async def claude_login_terminal() -> dict[str, Any]:
    """Abre o login do Claude Code numa janela de terminal desta máquina.

    O Interlinear não participa do login: ele só dá a partida no binário
    oficial, numa janela que é do usuário, como um atalho na área de trabalho.
    O link e o código ficam entre o Claude Code e a Anthropic, e não passam
    por aqui. É o que separa isto de oferecer login do Claude.ai, que a
    Anthropic proíbe a terceiros (docs/provedores.md).
    """
    global _login_opened_at

    claude = claude_executable()
    launcher = terminal_launcher()
    if launcher is None:
        raise ProviderError(
            "O Interlinear não consegue abrir uma janela de terminal daqui. "
            + (
                claude_login_hint()
                if in_container()
                else f"Rode num terminal: {claude_login_command()}"
            ),
            fatal=True,
        )

    now = time.time()
    if now - _login_opened_at < _LOGIN_COOLDOWN:
        return {"terminal": "", "already_open": True}

    # Entrar com a assinatura por cima de um login por chave de API exige sair
    # antes. Se o status não responder, tenta só entrar.
    relogin = False
    try:
        data = await ClaudeCliProvider(ProviderConfig(kind="claude_cli")).auth_status()
        relogin = bool(data.get("loggedIn")) and data.get("authMethod") != "claude.ai"
    except ProviderError:
        pass

    script = _write_login_script(claude, relogin=relogin)

    def spawn() -> subprocess.Popen:
        return subprocess.Popen(
            [*launcher, str(script)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    process = await asyncio.to_thread(spawn)
    # `open` e `start` saem na hora; um emulador de terminal fica vivo junto
    # com a janela. Código diferente de zero é o lançador falhando, e aí nada
    # abriu: o painel volta a ensinar o caminho do terminal.
    await asyncio.sleep(0.4)
    if process.poll() not in (None, 0):
        raise ProviderError(
            f"A janela de terminal não abriu ({Path(launcher[0]).name}). "
            f"Rode num terminal: {claude_login_command(relogin=relogin)}",
            fatal=True,
        )

    _login_opened_at = now
    return {"terminal": Path(launcher[0]).name, "already_open": False}


async def claude_logout() -> None:
    """Sai da conta Claude do Interlinear. O Claude Code da pessoa não muda."""
    claude_executable()
    await ClaudeCliProvider(ProviderConfig(kind="claude_cli")).logout()


async def claude_status() -> dict[str, Any]:
    """Estado do Claude Code para o painel "Conectar" das configurações.

    Só lê o `claude auth status`. O login acontece fora do Interlinear, pelo
    fluxo da Anthropic; aqui nada passa pelo token nem pelo código de login.
    """
    installed = claude_path() is not None
    status: dict[str, Any] = {
        "installed": installed,
        "container": in_container(),
        # Se dá para entrar por um clique no site, ou se o caminho é o terminal.
        "can_open_terminal": installed and terminal_launcher() is not None,
        # Onde fica o login, para o painel dizer; e o comando para entrar à mão.
        "config_dir": str(claude_config_dir()),
        "login_command": claude_login_command(),
        "logged_in": False,
        "subscription": False,
        "plan": "",
        "expires_at": None,
        "error": "",
    }
    if not installed:
        return status
    try:
        data = await ClaudeCliProvider(ProviderConfig(kind="claude_cli")).auth_status()
    except ProviderError as exc:
        status["error"] = str(exc)
        return status
    logged_in = bool(data.get("loggedIn"))
    subscription = logged_in and data.get("authMethod") == "claude.ai"
    status.update(
        # Logado por chave de API: para entrar com a assinatura, sair antes.
        login_command=claude_login_command(relogin=logged_in and not subscription),
        logged_in=logged_in,
        subscription=subscription,
        plan=data.get("subscriptionType") or "",
        expires_at=data.get("loginExpiresAt"),
    )
    return status


# --------------------------------------------------------------------------
# Registro
# --------------------------------------------------------------------------

_PROVIDERS: dict[str, type[Provider]] = {
    "openai": OpenAICompatProvider,
    "openai_compat": OpenAICompatProvider,
    "anthropic": AnthropicProvider,
    "google": GoogleProvider,
    "ollama": OllamaProvider,
    "lmstudio": LMStudioProvider,
    "claude_cli": ClaudeCliProvider,
}

# Metadados para a interface: o que mostrar e o que pedir ao usuário.
PROVIDER_CATALOG = [
    {
        "kind": "openai",
        "label": "OpenAI",
        "needs_key": True,
        "default_base_url": "https://api.openai.com/v1",
        "hint": "Chave em platform.openai.com",
    },
    {
        "kind": "anthropic",
        "label": "Anthropic",
        "needs_key": True,
        "default_base_url": "https://api.anthropic.com/v1",
        "hint": "Chave no console da Anthropic",
    },
    {
        "kind": "google",
        "label": "Google Gemini",
        "needs_key": True,
        "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "hint": "Chave no Google AI Studio. Tem camada gratuita generosa.",
    },
    {
        "kind": "openai_compat",
        "label": "Endpoint compatível (OpenRouter, DeepSeek, Groq…)",
        "needs_key": True,
        "default_base_url": "https://openrouter.ai/api/v1",
        "hint": "Qualquer serviço que fale o formato da OpenAI.",
    },
    {
        "kind": "lmstudio",
        "label": "LM Studio (local)",
        "needs_key": False,
        "default_base_url": LMSTUDIO_URL,
        "hint": "Ligue o servidor local na aba Developer do LM Studio.",
    },
    {
        "kind": "ollama",
        "label": "Ollama (local)",
        "needs_key": False,
        "default_base_url": OLLAMA_URL,
        "hint": "Precisa do Ollama rodando na máquina.",
    },
    {
        "kind": "claude_cli",
        "label": "Claude pela assinatura (experimental)",
        "needs_key": False,
        "needs_base_url": False,
        "default_base_url": "",
        "default_model": "sonnet",
        # Poucos modelos e sempre os mesmos: a tela mostra como opções.
        "fixed_models": True,
        "experimental": True,
        "hint": (
            "Usa o Claude Code, logado com a sua conta, e os limites do seu plano "
            "Pro ou Max, sem chave de API. Experimental: as regras da Anthropic para esse uso mudaram várias "
            "vezes, e o uso pesado pode restringir a conta. Veja docs/provedores.md."
        ),
    },
]


def build_provider(config: ProviderConfig) -> Provider:
    provider_class = _PROVIDERS.get(config.kind)
    if provider_class is None:
        raise ProviderError(f"Provedor desconhecido: {config.kind}")
    return provider_class(config)


def _error_text(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except (json.JSONDecodeError, ValueError):
        payload = None
    detail = extract_error_message(payload, response.text[:300] or "sem detalhes")
    return f"HTTP {response.status_code}: {detail}"
