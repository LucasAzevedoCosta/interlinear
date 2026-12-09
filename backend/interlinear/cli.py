"""O comando `interlinear`: sobe o servidor no computador e abre o navegador.

É o jeito de usar o Interlinear instalado como pacote (`uv tool install`), sem
Docker. Escuta só em 127.0.0.1, sem opção para mudar: fora do container não
há o compose limitando a porta, e expor na rede é coisa para o Docker
(docs/configuracao.md).
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Callable
from importlib import metadata

HOST = "127.0.0.1"
DEFAULT_PORT = 8000
# Sem --port, se a 8000 estiver ocupada, tenta as seguintes.
PORT_ATTEMPTS = 10


def version() -> str:
    try:
        return metadata.version("interlinear-epub")
    except metadata.PackageNotFoundError:
        return "desenvolvimento"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="interlinear",
        description="Abre o Interlinear no navegador. Para encerrar, Ctrl+C.",
    )
    parser.add_argument(
        "--port",
        type=int,
        help=f"porta em {HOST} (padrão: {DEFAULT_PORT}, ou a próxima livre)",
    )
    parser.add_argument("--no-browser", action="store_true", help="não abre o navegador sozinho")
    parser.add_argument("--version", action="version", version=f"Interlinear {version()}")
    return parser.parse_args(argv)


def _bind(port: int) -> socket.socket | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform != "win32":
        # Reabrir logo depois de fechar. No Windows a mesma opção deixaria
        # outro programa dividir a porta, então fica de fora.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((HOST, port))
    except OSError:
        sock.close()
        return None
    return sock


def open_socket(port: int | None) -> socket.socket | None:
    """O socket do servidor, já preso à porta.

    Com a porta escolhida pela pessoa, só ela serve. Sem porta, tenta a padrão
    e as seguintes. Quem recebe o socket é o uvicorn: entre achar a porta livre
    e o servidor subir, nenhum outro programa consegue pegá-la.
    """
    candidates = [port] if port else range(DEFAULT_PORT, DEFAULT_PORT + PORT_ATTEMPTS)
    for candidate in candidates:
        sock = _bind(candidate)
        if sock is not None:
            return sock
    return None


def open_when_ready(
    url: str,
    *,
    timeout: float = 30.0,
    opener: Callable[[str], object] = webbrowser.open,
) -> bool:
    """Espera o servidor responder em /api/health e abre a interface."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            # URL montada aqui, sempre http://127.0.0.1.
            with urllib.request.urlopen(f"{url}api/health", timeout=2):  # nosec B310
                opener(url)
                return True
        except OSError:
            time.sleep(0.25)
    return False


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.port is None and os.environ.get("INTERLINEAR_PORT", "").isdigit():
        args.port = int(os.environ["INTERLINEAR_PORT"])

    sock = open_socket(args.port)
    if sock is None:
        tried = (
            f"A porta {args.port}"
            if args.port
            else f"As portas {DEFAULT_PORT} a {DEFAULT_PORT + PORT_ATTEMPTS - 1}"
        )
        print(
            f"{tried} já está em uso. Feche o outro programa ou escolha outra com --port.",
            file=sys.stderr,
        )
        return 1

    # Só aqui: o --help e o --version não precisam carregar o app.
    import uvicorn

    from .config import data_root
    from .main import app

    port = sock.getsockname()[1]
    url = f"http://{HOST}:{port}/"
    print(f"Interlinear {version()} em {url}")
    print(f"Dados em {data_root()}")
    print("Para encerrar, Ctrl+C.")

    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()

    config = uvicorn.Config(
        app,
        host=HOST,
        port=port,
        log_level=os.environ.get("INTERLINEAR_LOG_LEVEL", "info").lower(),
    )
    try:
        uvicorn.Server(config).run(sockets=[sock])
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
