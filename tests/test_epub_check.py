"""Checagem estrutural do EPUB (core/epub_check.py) com EPUBs quebrados de propósito.

Cada teste parte de um EPUB bom, gravado pelo `write_epub`, e estraga uma
coisa só, para conferir que a checagem aponta aquele problema e nada além.
"""

from __future__ import annotations

import sys
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from interlinear.core import epub_check  # noqa: E402
from interlinear.core.blocks import Block, Chapter, Document  # noqa: E402
from interlinear.core.epub_check import Problem, check_epub, has_errors, size_limit  # noqa: E402
from interlinear.core.epub_write import LAYOUTS, write_epub  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
OPF = "OEBPS/content.opf"


def _document() -> Document:
    return Document(
        title="Alice",
        author="Lewis Carroll",
        chapters=[
            Chapter(
                title="Um",
                id="c1",
                blocks=[
                    Block(kind="heading1", text="Chapter One", translated="Capítulo Um", id="h1"),
                    Block(
                        kind="paragraph",
                        text="Down the <em>rabbit</em>-hole.",
                        translated="Pela toca do <em>coelho</em>.",
                        id="p1",
                    ),
                    Block(kind="image", text="", src="figura.png", id="i1"),
                ],
            )
        ],
        images={"figura.png": PNG},
    )


@pytest.fixture
def epub(tmp_path) -> Path:
    return write_epub(_document(), tmp_path / "livro.epub", layout="translated")


def _rewrite(
    source: Path,
    target: Path,
    *,
    change: Callable[[str, bytes], bytes | None] = lambda name, data: data,
    first: tuple[str, bytes, int] | None = None,
    extra: dict[str, bytes] | None = None,
) -> Path:
    """Copia o EPUB mudando o que `change` devolver (None tira o arquivo).

    `first` troca o primeiro item (nome, conteúdo, compressão), que no EPUB bom
    é o mimetype.
    """
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(target, "w") as new:
        for index, info in enumerate(old.infolist()):
            if index == 0 and first is not None:
                name, data, compression = first
                new.writestr(zipfile.ZipInfo(name), data, compress_type=compression)
                continue
            data = change(info.filename, old.read(info))
            if data is not None:
                new.writestr(info, data, compress_type=info.compress_type)
        for name, data in (extra or {}).items():
            new.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    return target


def _replace(name: str, old: bytes, new: bytes) -> Callable[[str, bytes], bytes | None]:
    def change(current: str, data: bytes) -> bytes | None:
        if current != name:
            return data
        assert old in data, f"{old!r} não está em {name}"
        return data.replace(old, new)

    return change


def _codes(problems: list[Problem]) -> list[tuple[str, str]]:
    return [(p.code, p.severity) for p in problems]


# --- EPUB bom ----------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS)
def test_epub_do_write_epub_passa_em_todos_os_formatos(tmp_path, layout):
    path = write_epub(_document(), tmp_path / f"{layout}.epub", layout=layout)
    assert check_epub(path) == []


def test_sem_limite_o_tamanho_nao_e_conferido(epub):
    assert check_epub(epub, max_bytes=None) == []
    assert check_epub(epub, max_bytes=epub.stat().st_size) == []


# --- Pacote e mimetype ---------------------------------------------------------


def test_arquivo_que_nao_e_zip(tmp_path):
    path = tmp_path / "x.epub"
    path.write_bytes(b"isto nao e um zip")
    problems = check_epub(path)
    assert _codes(problems) == [("zip", "erro")]
    assert has_errors(problems)


def test_mimetype_fora_do_primeiro_lugar(epub, tmp_path):
    with zipfile.ZipFile(epub) as old:
        mimetype = old.read("mimetype")
    broken = _rewrite(
        epub,
        tmp_path / "b.epub",
        first=("META-INF/outro.txt", b"x", zipfile.ZIP_STORED),
        extra={"mimetype": mimetype},
    )
    assert ("mimetype", "erro") in _codes(check_epub(broken))


def test_mimetype_comprimido(epub, tmp_path):
    broken = _rewrite(
        epub,
        tmp_path / "b.epub",
        first=("mimetype", b"application/epub+zip", zipfile.ZIP_DEFLATED),
    )
    problems = check_epub(broken)
    assert _codes(problems) == [("mimetype", "erro")]
    assert "comprimido" in problems[0].message


def test_mimetype_com_conteudo_errado(epub, tmp_path):
    broken = _rewrite(
        epub, tmp_path / "b.epub", first=("mimetype", b"application/zip", zipfile.ZIP_STORED)
    )
    problems = check_epub(broken)
    assert _codes(problems) == [("mimetype", "erro")]
    assert "application/epub+zip" in problems[0].message


# --- Container -------------------------------------------------------------------


def test_sem_container(epub, tmp_path):
    broken = _rewrite(
        epub,
        tmp_path / "b.epub",
        change=lambda name, data: None if name == "META-INF/container.xml" else data,
    )
    problems = check_epub(broken)
    assert _codes(problems) == [("container", "erro")]


def test_container_apontando_para_opf_que_nao_existe(epub, tmp_path):
    broken = _rewrite(
        epub,
        tmp_path / "b.epub",
        change=_replace("META-INF/container.xml", b"OEBPS/content.opf", b"OEBPS/livro.opf"),
    )
    problems = check_epub(broken)
    assert _codes(problems) == [("container", "erro")]
    assert "OEBPS/livro.opf" in problems[0].message


def test_container_malformado(epub, tmp_path):
    broken = _rewrite(
        epub,
        tmp_path / "b.epub",
        change=_replace("META-INF/container.xml", b"</rootfiles>", b""),
    )
    assert _codes(check_epub(broken)) == [("container", "erro")]


# --- OPF -------------------------------------------------------------------------


def test_opf_malformado(epub, tmp_path):
    broken = _rewrite(epub, tmp_path / "b.epub", change=_replace(OPF, b"</manifest>", b""))
    assert _codes(check_epub(broken)) == [("opf", "erro")]


@pytest.mark.parametrize("tag", ["title", "language", "identifier"])
def test_metadado_obrigatorio_vazio(epub, tmp_path, tag):
    def change(name: str, data: bytes) -> bytes:
        if name != OPF:
            return data
        text = data.decode()
        start = text.index(f"<dc:{tag}")
        end = text.index(f"</dc:{tag}>", start)
        opening_end = text.index(">", start) + 1
        return (text[:opening_end] + text[end:]).encode()

    broken = _rewrite(epub, tmp_path / "b.epub", change=change)
    problems = check_epub(broken)
    assert ("metadados", "erro") in _codes(problems)
    assert any(f"dc:{tag}" in p.message for p in problems)


def test_unique_identifier_sem_alvo(epub, tmp_path):
    broken = _rewrite(
        epub, tmp_path / "b.epub", change=_replace(OPF, b'id="pub-id"', b'id="outro"')
    )
    problems = check_epub(broken)
    assert _codes(problems) == [("metadados", "erro")]
    assert "pub-id" in problems[0].message


def test_item_do_manifesto_que_nao_esta_no_pacote(epub, tmp_path):
    broken = _rewrite(
        epub,
        tmp_path / "b.epub",
        change=lambda name, data: None if name == "OEBPS/images/figura.png" else data,
    )
    problems = check_epub(broken)
    assert _codes(problems) == [("manifesto", "erro")]
    assert "images/figura.png" in problems[0].message


def test_arquivo_fora_do_manifesto_e_aviso(epub, tmp_path):
    broken = _rewrite(epub, tmp_path / "b.epub", extra={"OEBPS/sobra.xhtml": b"<p/>"})
    problems = check_epub(broken)
    assert _codes(problems) == [("manifesto", "aviso")]
    assert not has_errors(problems)


def test_epub3_sem_nav(epub, tmp_path):
    broken = _rewrite(epub, tmp_path / "b.epub", change=_replace(OPF, b' properties="nav"', b""))
    problems = check_epub(broken)
    assert _codes(problems) == [("manifesto", "erro")]
    assert "nav" in problems[0].message


def test_epub2_sem_nav_passa(epub, tmp_path):
    def change(name: str, data: bytes) -> bytes:
        if name != OPF:
            return data
        return data.replace(b' properties="nav"', b"").replace(b'version="3.0"', b'version="2.0"')

    broken = _rewrite(epub, tmp_path / "b.epub", change=change)
    assert check_epub(broken) == []


def test_spine_vazio(epub, tmp_path):
    broken = _rewrite(
        epub, tmp_path / "b.epub", change=_replace(OPF, b'<itemref idref="ch1"/>', b"")
    )
    assert _codes(check_epub(broken)) == [("spine", "erro")]


def test_spine_citando_item_inexistente(epub, tmp_path):
    broken = _rewrite(
        epub, tmp_path / "b.epub", change=_replace(OPF, b'idref="ch1"', b'idref="ch9"')
    )
    problems = check_epub(broken)
    assert _codes(problems) == [("spine", "erro")]
    assert "ch9" in problems[0].message


def test_href_com_espaco_codificado(epub, tmp_path):
    # O href do manifesto é uma URL: "figura%20um.png" é o arquivo "figura um.png".
    def change(name: str, data: bytes) -> bytes:
        if name == OPF:
            return data.replace(b"images/figura.png", b"images/figura%20um.png")
        return data

    renamed = _rewrite(epub, tmp_path / "a.epub", change=change)
    with zipfile.ZipFile(renamed) as old, zipfile.ZipFile(tmp_path / "b.epub", "w") as new:
        for info in old.infolist():
            data = old.read(info)
            if info.filename == "OEBPS/images/figura.png":
                info = zipfile.ZipInfo("OEBPS/images/figura um.png")
            new.writestr(info, data, compress_type=zipfile.ZIP_STORED)
    assert check_epub(tmp_path / "b.epub") == []


# --- XHTML e imagens ---------------------------------------------------------------


def test_xhtml_malformado(epub, tmp_path):
    broken = _rewrite(
        epub, tmp_path / "b.epub", change=_replace("OEBPS/text/ch0001.xhtml", b"</body>", b"")
    )
    problems = check_epub(broken)
    assert _codes(problems) == [("xhtml", "erro")]
    assert problems[0].path == "OEBPS/text/ch0001.xhtml"


def test_xhtml_com_entidade_html_nao_declarada(epub, tmp_path):
    # &nbsp; vale em HTML, mas não em XHTML sem DTD: leitores estritos recusam.
    broken = _rewrite(
        epub,
        tmp_path / "b.epub",
        change=_replace("OEBPS/text/ch0001.xhtml", b"Pela toca", b"Pela&nbsp;toca"),
    )
    assert _codes(check_epub(broken)) == [("xhtml", "erro")]


def test_xhtml_com_entidade_externa_nao_e_resolvida(epub, tmp_path):
    payload = (
        b'<?xml version="1.0"?><!DOCTYPE html [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b'<html xmlns="http://www.w3.org/1999/xhtml"><body><p>&x;</p></body></html>'
    )
    broken = _rewrite(
        epub,
        tmp_path / "b.epub",
        change=lambda name, data: payload if name == "OEBPS/text/ch0001.xhtml" else data,
    )
    # Bem formado (a entidade está declarada); o que importa é não ler o arquivo.
    problems = check_epub(broken)
    assert all("root:" not in p.message for p in problems)


def test_imagem_de_tipo_fora_do_nucleo(epub, tmp_path):
    broken = _rewrite(epub, tmp_path / "b.epub", change=_replace(OPF, b"image/png", b"image/tiff"))
    problems = check_epub(broken)
    assert _codes(problems) == [("imagem", "erro")]
    assert "image/tiff" in problems[0].message


def test_imagem_com_conteudo_de_outro_tipo_e_aviso(epub, tmp_path):
    broken = _rewrite(epub, tmp_path / "b.epub", change=_replace(OPF, b"image/png", b"image/jpeg"))
    problems = check_epub(broken)
    assert _codes(problems) == [("imagem", "aviso")]
    assert not has_errors(problems)


# --- Tamanho -------------------------------------------------------------------------


def test_acima_do_limite_bloqueia_e_cita_as_maiores_imagens(tmp_path):
    document = _document()
    document.images = {"grande.png": PNG + bytes(range(256)) * 400, "figura.png": PNG}
    path = write_epub(document, tmp_path / "grande.epub")
    limit = path.stat().st_size - 1
    problems = check_epub(path, max_bytes=limit)
    assert _codes(problems) == [("tamanho", "erro")]
    message = problems[0].message
    assert "Reduza as imagens" in message
    assert message.index("grande.png") < message.index("figura.png")


def test_limite_por_forma_de_envio():
    assert size_limit("google") == 25_000_000
    assert size_limit("smtp", "smtp.gmail.com") == 25_000_000
    assert size_limit("smtp", " SMTP.Gmail.com. ") == 25_000_000
    assert size_limit("smtp", "smtp.mail.yahoo.com") == 50_000_000
    assert size_limit("smtp", "smtp.mail.me.com") == 50_000_000
    with pytest.raises(ValueError):
        size_limit("drive")


def test_limites_batem_com_as_fixtures_da_fase0():
    import json

    pasta = Path(__file__).parent / "fixtures" / "envio_kindle"
    amazon = json.loads((pasta / "amazon" / "send_to_kindle.json").read_text(encoding="utf-8"))
    assert epub_check.AMAZON_LIMIT == amazon["limites_email"]["tamanho_total_mb"] * 1_000_000
    gmail = json.loads((pasta / "gmail" / "send.json").read_text(encoding="utf-8"))
    # O EPUB em base64 (×4/3) com o limite do Gmail cabe na mensagem da API.
    assert epub_check.GMAIL_LIMIT * 4 / 3 < int(gmail["metodo"]["mediaUpload"]["maxSize"])


def test_problema_vira_dicionario():
    problem = Problem("xhtml", "erro", "mensagem", "OEBPS/x.xhtml")
    assert problem.to_dict() == {
        "code": "xhtml",
        "severity": "erro",
        "message": "mensagem",
        "path": "OEBPS/x.xhtml",
    }


# --- Rota GET /api/projects/{id}/export/check ---------------------------------------


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from interlinear.deps import reset_caches

    monkeypatch.setenv("INTERLINEAR_DATA_DIR", str(tmp_path))
    reset_caches()
    from interlinear.main import app

    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client
    reset_caches()


def _create(document: Document) -> str:
    from interlinear.deps import get_store

    return get_store().create(document, source_kind="epub", source_filename="x.epub").id


def test_rota_sem_problemas(client):
    project_id = _create(_document())
    response = client.get(f"/api/projects/{project_id}/export/check?layout=paragraph")
    assert response.status_code == 200, response.text
    assert response.json() == {"layout": "paragraph", "problems": []}


def test_rota_aponta_o_problema_e_o_download_continua(client):
    from interlinear.deps import get_store

    document = _document()
    document.images = {"figura.png": b"\x89PNG-falso"}
    project_id = _create(document)

    response = client.get(f"/api/projects/{project_id}/export/check")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["layout"] == "translated"
    assert [(p["code"], p["severity"]) for p in body["problems"]] == [("imagem", "aviso")]
    assert body["problems"][0]["path"] == "OEBPS/images/figura.png"

    # A checagem não grava nada na pasta do projeto, e o download segue igual.
    assert not list(get_store().project_dir(project_id).glob("*.epub"))
    assert client.get(f"/api/projects/{project_id}/export").status_code == 200


def test_rota_nao_bloqueia_o_download_nem_com_erro(client, monkeypatch):
    from interlinear.routes import projects

    project_id = _create(_document())
    erro = Problem("xhtml", "erro", "XHTML malformado", "OEBPS/text/ch0001.xhtml")
    monkeypatch.setattr(projects, "check_epub", lambda path, **kwargs: [erro])

    body = client.get(f"/api/projects/{project_id}/export/check").json()
    assert body["problems"] == [erro.to_dict()]
    assert client.get(f"/api/projects/{project_id}/export").status_code == 200


def test_rota_sem_limite_de_tamanho(client, monkeypatch):
    from interlinear.routes import projects

    chamadas: list[dict] = []

    def espiao(path, **kwargs):
        chamadas.append(kwargs)
        return []

    monkeypatch.setattr(projects, "check_epub", espiao)
    client.get(f"/api/projects/{_create(_document())}/export/check").raise_for_status()
    assert chamadas == [{}]


def test_rota_formato_desconhecido_e_projeto_inexistente(client):
    project_id = _create(_document())
    assert client.get(f"/api/projects/{project_id}/export/check?layout=x").status_code == 400
    assert client.get("/api/projects/nao-existe/export/check").status_code == 404
