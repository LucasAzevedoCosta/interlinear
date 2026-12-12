"""Ponto de entrada da aplicação.

O servidor serve a API e os arquivos da interface no mesmo endereço, o que
evita CORS. Roda no container (Dockerfile), onde quem limita o acesso à
máquina local é o compose, que publica a porta em 127.0.0.1; ou instalado no
computador, pelo comando `interlinear` (cli.py), que só escuta em 127.0.0.1.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import data_root
from .routes import ai, google, imports, kindle, projects, review, workspace

logging.basicConfig(
    level=os.environ.get("INTERLINEAR_LOG_LEVEL", "INFO"),
    format="%(asctime)s  %(levelname)-7s %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("interlinear")


def find_frontend() -> Path:
    """A pasta da interface: dentro do pacote instalado, ou na raiz do código.

    O pacote (pyproject.toml) leva frontend/ para dentro de interlinear/; no
    código-fonte e no container ela fica ao lado de backend/.
    """
    here = Path(__file__).resolve().parent
    packaged = here / "frontend"
    if packaged.is_dir():
        return packaged
    return here.parents[1] / "frontend"


FRONTEND_DIR = find_frontend()


@asynccontextmanager
async def lifespan(app: FastAPI):
    root = data_root()
    root.mkdir(parents=True, exist_ok=True)
    log.info("Dados em %s", root)
    yield
    log.info("Encerrando")


app = FastAPI(
    title="Interlinear",
    description="Converte PDF em EPUB, edita e traduz com a IA de sua escolha.",
    version="0.2.0",
    lifespan=lifespan,
)

app.include_router(projects.router)
app.include_router(imports.router)
app.include_router(ai.router)
app.include_router(review.router)
app.include_router(workspace.router)
app.include_router(kindle.router)
app.include_router(google.router)


# Escutar só em 127.0.0.1 não basta: um site aberto no navegador alcança a API
# por DNS rebinding (o domínio dele passa a apontar para 127.0.0.1) ou mandando
# formulários direto para cá. O Host denuncia o primeiro caso, o Origin o segundo.
def _allowed_hosts() -> set[str]:
    extra = os.environ.get("INTERLINEAR_ALLOWED_HOSTS", "")
    return {"127.0.0.1", "localhost", "::1"} | {
        host.strip().lower() for host in extra.split(",") if host.strip()
    }


ALLOWED_HOSTS = _allowed_hosts()
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _hostname(value: str) -> str:
    """Nome do host sem porta e sem colchetes, de um Host ou de uma URL."""
    if "//" not in value:
        value = f"//{value}"
    try:
        return (urlsplit(value).hostname or "").lower()
    except ValueError:
        return ""


@app.middleware("http")
async def local_only(request: Request, call_next):
    if "*" not in ALLOWED_HOSTS:
        if _hostname(request.headers.get("host", "")) not in ALLOWED_HOSTS:
            return JSONResponse(status_code=400, content={"detail": "Host não permitido"})

        origin = request.headers.get("origin")
        if (
            origin
            and request.method not in _SAFE_METHODS
            and _hostname(origin) not in ALLOWED_HOSTS
        ):
            return JSONResponse(status_code=403, content={"detail": "Origem não permitida"})

    return await call_next(request)


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "data_dir": str(data_root())}


@app.exception_handler(ValueError)
async def value_error_handler(_request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


# A interface é servida por último para não capturar as rotas da API.
if FRONTEND_DIR.exists():
    app.mount(
        "/assets",
        StaticFiles(directory=FRONTEND_DIR / "assets")
        if (FRONTEND_DIR / "assets").exists()
        else StaticFiles(directory=FRONTEND_DIR),
        name="assets",
    )

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")

    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    log.warning("Interface não encontrada em %s; servindo só a API", FRONTEND_DIR)
