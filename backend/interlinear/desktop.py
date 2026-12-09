"""O Interlinear como aplicativo: o que o instalador (.dmg, .exe) abre.

Faz o mesmo que o comando `interlinear` (cli.py), mais o que quem abre um app
com duplo clique precisa:

- uma janelinha que diz que o app está aberto, com "Abrir no navegador",
  "Pasta dos livros" e "Sair". Sem ela, fechar a aba do navegador deixaria o
  servidor rodando escondido, e a pessoa não saberia como encerrar;
- abrir de novo não sobe um segundo servidor: só abre o navegador no que já
  está rodando;
- o Tesseract que vem dentro do app (packaging/), com os idiomas dele;
- o PATH do usuário: aberto pelo Finder, o app herda um PATH mínimo e não
  acharia o Claude Code instalado no terminal;
- sem console, a saída vai para um arquivo na pasta de dados.

A janela é Tk (tkinter, da biblioteca padrão), e não um ícone na barra de
menus: as bibliotecas de ícone de bandeja são LGPL ou GPL (docs/licencas.md).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path

from . import cli
from .config import data_root

LOG_NAME = "interlinear.log"


def bundle_dir() -> Path | None:
    """A pasta do app empacotado pelo PyInstaller, ou None rodando do código."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return None


def use_bundled_tesseract(base: Path) -> bool:
    """Aponta o OCR para o Tesseract que vem dentro do app, se houver."""
    folder = base / "tesseract"
    exe = folder / ("tesseract.exe" if sys.platform == "win32" else "tesseract")
    if not exe.is_file():
        return False
    os.environ.setdefault("INTERLINEAR_TESSERACT", str(exe))
    # Tesseract 4+: TESSDATA_PREFIX é a própria pasta dos idiomas.
    os.environ.setdefault("TESSDATA_PREFIX", str(folder / "tessdata"))
    return True


def _login_shell_path(run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """O PATH que o terminal da pessoa teria (macOS e Linux).

    Roda o shell dela como login, só para imprimir o PATH. É o que o Terminal
    faz ao abrir; aqui com limite de tempo, para um .zshrc lento não travar o
    app.
    """
    shell = os.environ.get("SHELL") or "/bin/zsh"
    try:
        result = run(
            [shell, "-l", "-c", 'printf "%s" "$PATH"'],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def user_path(
    current: str,
    *,
    platform: str | None = None,
    home: Path | None = None,
    login_path: Callable[[], str] = _login_shell_path,
) -> str:
    """O PATH completo: o atual, o do terminal e os lugares de costume.

    Os lugares de costume cobrem o instalador oficial do Claude Code
    (~/.local/bin, ~/.claude/local), o Homebrew e o npm global.
    """
    platform = platform or sys.platform
    home = home or Path.home()
    parts = [p for p in current.split(os.pathsep) if p]
    if platform == "win32":
        appdata = os.environ.get("APPDATA") or str(home / "AppData" / "Roaming")
        parts += [str(home / ".local" / "bin"), str(Path(appdata) / "npm")]
    else:
        parts += login_path().split(os.pathsep)
        parts += [
            str(home / ".local" / "bin"),
            str(home / ".claude" / "local"),
            "/opt/homebrew/bin",
            "/usr/local/bin",
            str(home / ".npm-global" / "bin"),
        ]
    seen: set[str] = set()
    unique = [p for p in parts if p and not (p in seen or seen.add(p))]
    return os.pathsep.join(unique)


def running_instance(timeout: float = 0.5) -> str | None:
    """O endereço de um Interlinear já aberto, com a mesma pasta de dados.

    Confere a pasta para não confundir com outra coisa rodando na porta (ou
    com outro Interlinear, de outro usuário ou do Docker).
    """
    ours = str(data_root())
    for port in range(cli.DEFAULT_PORT, cli.DEFAULT_PORT + cli.PORT_ATTEMPTS):
        url = f"http://{cli.HOST}:{port}/"
        try:
            # URL montada aqui, sempre http://127.0.0.1.
            with urllib.request.urlopen(f"{url}api/health", timeout=timeout) as resp:  # nosec B310
                health = json.loads(resp.read())
        except (OSError, ValueError):
            continue
        if isinstance(health, dict) and health.get("data_dir") == ours:
            return url
    return None


def redirect_output(folder: Path) -> Path:
    """Sem console, print e logs vão para um arquivo na pasta de dados."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / LOG_NAME
    # Um arquivo só, recomeçado a cada abertura: não cresce sem limite.
    stream = path.open("w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = stream
    return path


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)  # nosec B606
    else:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, str(path)])  # nosec B603


def run_window(url: str, folder: Path) -> None:
    """A janela do app. Fechá-la (ou "Sair") encerra o Interlinear."""
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Interlinear")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=20)
    frame.grid()
    ttk.Label(frame, text="O Interlinear está aberto no navegador.", font=("", 13, "bold")).grid(
        column=0, row=0, columnspan=3, sticky="w"
    )
    ttk.Label(frame, text=url, foreground="#378ef0").grid(
        column=0, row=1, columnspan=3, sticky="w", pady=(4, 14)
    )
    ttk.Button(frame, text="Abrir no navegador", command=lambda: webbrowser.open(url)).grid(
        column=0, row=2, padx=(0, 6)
    )
    ttk.Button(frame, text="Pasta dos livros", command=lambda: open_folder(folder)).grid(
        column=1, row=2, padx=(0, 6)
    )
    ttk.Button(frame, text="Sair", command=root.destroy).grid(column=2, row=2)
    ttk.Label(
        frame,
        text="Fechar esta janela encerra o Interlinear.",
        foreground="#808080",
    ).grid(column=0, row=3, columnspan=3, sticky="w", pady=(14, 0))
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()


def show_error(message: str) -> None:
    """Um aviso na tela, para quem abriu o app sem terminal."""
    print(message, file=sys.stderr)
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Interlinear", message)
        root.destroy()
    except Exception as exc:  # sem Tk, o print acima é o que resta
        print(f"(sem janela para o aviso: {exc})", file=sys.stderr)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="Interlinear")
    parser.add_argument("--port", type=int)
    parser.add_argument("--no-browser", action="store_true")
    # Sem a janela: o servidor roda até o processo ser encerrado. É como a CI
    # confere o app empacotado, numa máquina sem tela.
    parser.add_argument("--no-window", action="store_true")
    parser.add_argument("--version", action="version", version=f"Interlinear {cli.version()}")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    base = bundle_dir()
    if base is not None:
        use_bundled_tesseract(base)
        os.environ["PATH"] = user_path(os.environ.get("PATH", ""))
    if (base is not None and not args.no_window) or sys.stdout is None or sys.stderr is None:
        redirect_output(data_root())

    existing = running_instance()
    if existing:
        print(f"O Interlinear já está aberto em {existing}")
        if not args.no_browser:
            webbrowser.open(existing)
        return 0

    sock = cli.open_socket(args.port)
    if sock is None:
        show_error(
            "Não há porta livre para o Interlinear "
            f"({cli.DEFAULT_PORT} a {cli.DEFAULT_PORT + cli.PORT_ATTEMPTS - 1}). "
            "Feche outro programa e abra de novo."
        )
        return 1

    import uvicorn

    from .main import app

    port = sock.getsockname()[1]
    url = f"http://{cli.HOST}:{port}/"
    print(f"Interlinear {cli.version()} em {url}")
    print(f"Dados em {data_root()}")

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=cli.HOST,
            port=port,
            log_level=os.environ.get("INTERLINEAR_LOG_LEVEL", "info").lower(),
        )
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        opener = (lambda _url: None) if args.no_browser else webbrowser.open
        if not cli.open_when_ready(url, opener=opener):
            show_error("O Interlinear não conseguiu abrir. Veja o arquivo " + LOG_NAME)
            return 1
        if args.no_window:
            thread.join()
        else:
            run_window(url, data_root())
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
    return 0
