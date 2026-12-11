"""Checagem estrutural de um EPUB antes de ele sair do app.

O envio ao Kindle é uma integração sem retorno: a Amazon recusa um arquivo
quebrado (código E001) avisando só a dona do Kindle, por e-mail, e o app nunca
fica sabendo. Por isso checamos antes as regras que mais derrubam um EPUB, sem
depender do epubcheck oficial (Java, pesado demais para o instalador).

Não é um validador completo. Cobre o que o próprio `epub_write` promete e o
que costuma quebrar num EPUB vindo de fora: o pacote ZIP, o `mimetype`, o
container, o OPF (metadados, manifesto, spine), o XHTML bem formado, os tipos
de imagem e o tamanho.

Cada problema tem uma gravidade:

- "erro": o leitor ou a Amazon provavelmente recusam o arquivo. Bloqueia o
  envio.
- "aviso": o arquivo abre, mas foge da especificação (por exemplo, um arquivo
  no pacote que o manifesto não cita, que o epubcheck também trata como aviso).
"""

from __future__ import annotations

import posixpath
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from lxml import etree

OPF_NS = "http://www.idpf.org/2007/opf"
DC_NS = "http://purl.org/dc/elements/1.1/"
CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"

MIMETYPE = b"application/epub+zip"

# Tipos de imagem do núcleo do EPUB 3.3: os que todo leitor tem de abrir sem
# alternativa. O `epub_write` só grava estes.
CORE_IMAGE_TYPES = frozenset(
    {"image/gif", "image/jpeg", "image/png", "image/svg+xml", "image/webp"}
)

# Assinatura (primeiros bytes) de cada tipo, para pegar um PNG declarado como
# JPEG e afins. O SVG é texto e fica de fora.
_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "image/gif": (b"GIF87a", b"GIF89a"),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
}

# Limites de tamanho por forma de envio, em bytes (decisão do usuário,
# 2026-12-11; fontes em docs-local/envio-kindle-fase0.md):
# - Amazon: 50 MB por e-mail, para qualquer forma de envio.
# - Gmail (pela API ou pelo SMTP do Gmail): 25 MB de anexo. A API aceita
#   mensagens de até 35 MiB, mas o anexo cresce 4/3 em base64; 25 MB de EPUB
#   ficam abaixo dos dois limites.
# Usamos MB decimal, como as páginas da Amazon e do Google: fica um pouco
# abaixo do MiB, do lado seguro.
AMAZON_LIMIT = 50_000_000
GMAIL_LIMIT = 25_000_000
GMAIL_SMTP_HOSTS = frozenset({"smtp.gmail.com", "smtp.googlemail.com"})
SEND_METHODS = ("google", "smtp")

# Quantas imagens grandes citar na mensagem de tamanho.
_BIGGEST_IMAGES = 3


@dataclass(frozen=True)
class Problem:
    """Um problema encontrado, com mensagem pronta para quem usa o app."""

    code: str
    severity: str  # "erro" ou "aviso"
    message: str
    path: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def size_limit(method: str, smtp_host: str = "") -> int:
    """O maior EPUB, em bytes, que a forma de envio aceita.

    `method` é "google" (Gmail API) ou "smtp"; no SMTP, o servidor do Gmail
    tem o limite do Gmail e os outros ficam com o da Amazon.
    """
    if method == "google":
        return GMAIL_LIMIT
    if method == "smtp":
        host = smtp_host.strip().lower().rstrip(".")
        return GMAIL_LIMIT if host in GMAIL_SMTP_HOSTS else AMAZON_LIMIT
    raise ValueError(f"Forma de envio desconhecida: {method}")


def has_errors(problems: list[Problem]) -> bool:
    return any(p.severity == "erro" for p in problems)


def _mb(size: int) -> str:
    return f"{size / 1_000_000:.1f}".replace(".", ",") + " MB"


def _xml_parser() -> etree.XMLParser:
    # O EPUB pode vir de fora (importado): sem entidades externas, sem DTD e
    # sem rede, para um XML malicioso não ler arquivos nem fazer requisições.
    return etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)


def _parse(data: bytes) -> etree._Element:
    return etree.fromstring(data, _xml_parser())


def _first_line(exc: Exception) -> str:
    return str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__


def check_epub(path: str | Path, *, max_bytes: int | None = None) -> list[Problem]:
    """Confere o EPUB em `path` e devolve a lista de problemas (vazia se ok).

    `max_bytes` é o limite de tamanho da forma de envio (`size_limit`); sem
    ele, o tamanho não é conferido (download comum).
    """
    path = Path(path)
    problems: list[Problem] = []

    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        return [Problem("zip", "erro", f"O arquivo não é um EPUB (ZIP) válido: {exc}.")]

    with archive:
        if max_bytes is not None:
            problems += _check_size(path.stat().st_size, max_bytes, archive)
        problems += _check_mimetype(archive)
        opf_path = _check_container(archive, problems)
        if opf_path is not None:
            problems += _check_package(archive, opf_path)

    return problems


def _check_size(size: int, max_bytes: int, archive: zipfile.ZipFile) -> list[Problem]:
    if size <= max_bytes:
        return []
    images = sorted(
        (info for info in archive.infolist() if _looks_like_image(info.filename)),
        key=lambda info: info.compress_size,
        reverse=True,
    )[:_BIGGEST_IMAGES]
    hint = "Reduza as imagens do livro (tamanho ou qualidade) e tente de novo."
    if images:
        names = ", ".join(
            f"{posixpath.basename(i.filename)} ({_mb(i.compress_size)})" for i in images
        )
        hint += f" As maiores: {names}."
    return [
        Problem(
            "tamanho",
            "erro",
            f"O EPUB tem {_mb(size)}, acima do limite de {_mb(max_bytes)} desta forma de "
            f"envio. {hint}",
        )
    ]


def _looks_like_image(name: str) -> bool:
    return Path(name).suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}


def _check_mimetype(archive: zipfile.ZipFile) -> list[Problem]:
    infos = archive.infolist()
    if not infos or infos[0].filename != "mimetype":
        return [
            Problem(
                "mimetype",
                "erro",
                "O arquivo 'mimetype' precisa ser o primeiro do pacote.",
                "mimetype",
            )
        ]
    problems = []
    first = infos[0]
    if first.compress_type != zipfile.ZIP_STORED:
        problems.append(
            Problem("mimetype", "erro", "O arquivo 'mimetype' não pode ser comprimido.", "mimetype")
        )
    if archive.read(first) != MIMETYPE:
        problems.append(
            Problem(
                "mimetype",
                "erro",
                "O arquivo 'mimetype' precisa conter exatamente 'application/epub+zip'.",
                "mimetype",
            )
        )
    return problems


def _check_container(archive: zipfile.ZipFile, problems: list[Problem]) -> str | None:
    """Confere o container.xml e devolve o caminho do OPF, se der para achar."""
    where = "META-INF/container.xml"
    try:
        root = _parse(archive.read(where))
    except KeyError:
        problems.append(Problem("container", "erro", f"Falta o {where}.", where))
        return None
    except etree.XMLSyntaxError as exc:
        problems.append(
            Problem("container", "erro", f"{where} malformado: {_first_line(exc)}.", where)
        )
        return None

    rootfile = root.find(f".//{{{CONTAINER_NS}}}rootfile")
    opf_path = rootfile.get("full-path") if rootfile is not None else None
    if not opf_path:
        problems.append(Problem("container", "erro", f"O {where} não aponta para o .opf.", where))
        return None
    if opf_path not in archive.namelist():
        problems.append(
            Problem(
                "container",
                "erro",
                f"O {where} aponta para '{opf_path}', que não está no pacote.",
                where,
            )
        )
        return None
    return opf_path


def _resolve(opf_dir: str, href: str) -> str:
    """Caminho no ZIP de um href do manifesto (relativo ao OPF, URL-encoded)."""
    target = unquote(urlsplit(href).path)
    return posixpath.normpath(posixpath.join(opf_dir, target)) if opf_dir else target


def _check_package(archive: zipfile.ZipFile, opf_path: str) -> list[Problem]:
    problems: list[Problem] = []
    try:
        opf = _parse(archive.read(opf_path))
    except etree.XMLSyntaxError as exc:
        return [Problem("opf", "erro", f"O .opf está malformado: {_first_line(exc)}.", opf_path)]

    problems += _check_metadata(opf, opf_path)

    opf_dir = posixpath.dirname(opf_path)
    names = set(archive.namelist())
    manifest: dict[str, tuple[str, str]] = {}  # id -> (caminho no ZIP, media-type)
    has_nav = False

    for item in opf.iterfind(f"{{{OPF_NS}}}manifest/{{{OPF_NS}}}item"):
        item_id = item.get("id", "")
        href = item.get("href", "")
        media = item.get("media-type", "")
        if urlsplit(href).scheme:
            # Recurso remoto (raro, e só em EPUB 3): não está no pacote por definição.
            manifest[item_id] = (href, media)
            continue
        target = _resolve(opf_dir, href)
        manifest[item_id] = (target, media)
        if "nav" in (item.get("properties") or "").split():
            has_nav = True
        if target not in names:
            problems.append(
                Problem(
                    "manifesto",
                    "erro",
                    f"O manifesto cita '{href}', que não está no pacote.",
                    opf_path,
                )
            )
            continue
        if media == "application/xhtml+xml":
            problems += _check_xhtml(archive, target)
        elif media.startswith("image/"):
            problems += _check_image(archive, target, media)

    # O sumário `nav` é exigência do EPUB 3; um EPUB 2 importado usa só o NCX.
    if not has_nav and (opf.get("version") or "3").startswith("3"):
        problems.append(
            Problem(
                "manifesto",
                "erro",
                'Falta o sumário do EPUB 3 (item do manifesto com properties="nav").',
                opf_path,
            )
        )

    declared = {target for target, _ in manifest.values()}
    for name in sorted(names):
        if name.endswith("/") or name == "mimetype" or name.startswith("META-INF/"):
            continue
        if name != opf_path and name not in declared:
            problems.append(
                Problem(
                    "manifesto",
                    "aviso",
                    f"'{name}' está no pacote mas não no manifesto.",
                    name,
                )
            )

    problems += _check_spine(opf, manifest, opf_path)
    return problems


def _check_metadata(opf: etree._Element, opf_path: str) -> list[Problem]:
    problems = []
    metadata = opf.find(f"{{{OPF_NS}}}metadata")
    labels = {"title": "o título", "language": "o idioma", "identifier": "o identificador"}
    for tag, label in labels.items():
        found = metadata is not None and any(
            (element.text or "").strip() for element in metadata.iterfind(f"{{{DC_NS}}}{tag}")
        )
        if not found:
            problems.append(
                Problem("metadados", "erro", f"Falta {label} do livro (dc:{tag}).", opf_path)
            )

    unique = opf.get("unique-identifier")
    if metadata is not None and unique:
        ids = {element.get("id") for element in metadata.iterfind(f"{{{DC_NS}}}identifier")}
        if unique not in ids:
            problems.append(
                Problem(
                    "metadados",
                    "erro",
                    f"O unique-identifier '{unique}' não aponta para nenhum dc:identifier.",
                    opf_path,
                )
            )
    return problems


def _check_spine(
    opf: etree._Element, manifest: dict[str, tuple[str, str]], opf_path: str
) -> list[Problem]:
    refs = [ref.get("idref", "") for ref in opf.iterfind(f"{{{OPF_NS}}}spine/{{{OPF_NS}}}itemref")]
    if not refs:
        return [Problem("spine", "erro", "A ordem de leitura (spine) está vazia.", opf_path)]
    return [
        Problem(
            "spine",
            "erro",
            f"A ordem de leitura cita '{ref}', que não está no manifesto.",
            opf_path,
        )
        for ref in refs
        if ref not in manifest
    ]


def _check_xhtml(archive: zipfile.ZipFile, target: str) -> list[Problem]:
    try:
        _parse(archive.read(target))
    except etree.XMLSyntaxError as exc:
        return [
            Problem("xhtml", "erro", f"XHTML malformado em '{target}': {_first_line(exc)}.", target)
        ]
    return []


def _check_image(archive: zipfile.ZipFile, target: str, media: str) -> list[Problem]:
    if media not in CORE_IMAGE_TYPES:
        return [
            Problem(
                "imagem",
                "erro",
                f"'{target}' é {media}, um tipo de imagem que o EPUB não garante. "
                "Use JPEG, PNG, GIF, SVG ou WebP.",
                target,
            )
        ]
    signatures = _SIGNATURES.get(media)
    if media == "image/webp":
        with archive.open(target) as handle:
            head = handle.read(12)
        ok = head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    elif signatures:
        with archive.open(target) as handle:
            head = handle.read(8)
        ok = head.startswith(signatures)
    else:
        ok = True
    if ok:
        return []
    return [
        Problem(
            "imagem",
            "aviso",
            f"'{target}' foi declarada como {media}, mas o conteúdo não parece ser desse tipo.",
            target,
        )
    ]
