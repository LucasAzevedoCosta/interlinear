"""Usa o aplicativo empacotado como a interface usaria: importa, renderiza, exporta.

Roda na CI dos instaladores (.github/workflows/instaladores.yml), depois do
teste de fumaça. Pega o que ele não vê: o pdfminer lendo um PDF de verdade,
o PDFium renderizando a página original e, com o OCR forçado, o Tesseract
embutido lendo a página (o `configs/hocr` e os idiomas no lugar).

    python tests/app_ponta_a_ponta.py <executável do app>

Precisa do reportlab (gera o PDF) e do httpx no Python que roda o roteiro.
Não é coletado pelo pytest.
"""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_fixture import gerar  # noqa: E402

PORT = 8777
BASE = f"http://127.0.0.1:{PORT}"


def importar(pdf: Path, mode: str) -> dict:
    with pdf.open("rb") as handle:
        job = httpx.post(
            f"{BASE}/api/imports",
            files={"file": ("livro.pdf", handle, "application/pdf")},
            data={"ocr_mode": mode, "purpose": "convert"},
            timeout=60,
        ).json()["import"]
    deadline = time.monotonic() + 300
    while job["status"] not in ("done", "error", "failed", "cancelled"):
        if time.monotonic() > deadline:
            sys.exit(f"a importação ({mode}) não terminou em 5 minutos")
        time.sleep(0.5)
        job = httpx.get(f"{BASE}/api/imports/{job['id']}").json()["import"]
    assert job["status"] == "done", job
    return job


def conferir(job: dict, mode: str) -> None:
    pid = job["project_id"]
    summary = httpx.get(f"{BASE}/api/projects/{pid}").json()["project"]["import_summary"]
    if mode == "force":
        # Todas as páginas passaram pelo Tesseract, e não pelo texto do PDF.
        assert summary["pages"] and summary["ocr_pages"] == summary["pages"], summary
    png = httpx.get(f"{BASE}/api/projects/{pid}/source/pages/1", timeout=60)
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG", png.status_code

    epub = httpx.get(f"{BASE}/api/projects/{pid}/export", params={"layout": "original"}, timeout=60)
    archive = zipfile.ZipFile(io.BytesIO(epub.content))
    assert "META-INF/container.xml" in archive.namelist()
    text = " ".join(
        archive.read(name).decode("utf-8", "replace")
        for name in archive.namelist()
        if name.endswith(".xhtml")
    )
    # Com o OCR forçado, o texto veio do Tesseract, não do PDF.
    assert "relojoeiro" in text.lower(), f"[{mode}] o texto do livro não está no EPUB"
    print(
        f"[{mode}] {summary['pages']} páginas, {summary['ocr_pages']} pelo OCR "
        f"({summary['ocr_languages'] or '-'}), em {job['elapsed_seconds']}s; "
        "página 1 renderizada; EPUB com o texto do livro"
    )


def main() -> int:
    exe = str(Path(sys.argv[1]).resolve())
    app = subprocess.Popen(
        [exe, "--no-window", "--no-browser", "--port", str(PORT)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(120):
            try:
                httpx.get(f"{BASE}/api/health")
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        with tempfile.TemporaryDirectory() as folder:
            pdf = gerar(Path(folder) / "livro.pdf")
            for mode in ("auto", "force"):
                conferir(importar(pdf, mode), mode)
    finally:
        app.terminate()
        try:
            app.wait(timeout=10)
        except subprocess.TimeoutExpired:
            app.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
