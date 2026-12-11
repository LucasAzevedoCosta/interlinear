# Licenças das dependências

Resumo: o Interlinear pode ser MIT porque todas as dependências são MIT, BSD ou
Apache. Essa
não é a escolha óbvia neste domínio, e vale explicar por quê — para que ninguém
troque uma biblioteca por outra sem perceber o efeito.

## O que está em uso

| Biblioteca       | Licença | Para quê                     |
| ---------------- | ------- | ---------------------------- |
| `pdfminer.six`   | MIT     | Extração de texto de PDF     |
| `lxml`           | BSD     | Leitura de XHTML e OPF       |
| `fastapi`        | MIT     | Servidor HTTP                |
| `uvicorn`        | BSD     | Execução do servidor         |
| `httpx`          | BSD     | Cliente dos provedores de IA |
| `python-multipart` | Apache-2.0 | Upload de arquivos     |
| `pypdfium2`      | Apache-2.0 / BSD-3 | Renderiza páginas para o OCR |
| `keyring`        | MIT     | Guarda a senha do SMTP no chaveiro do sistema |

O `keyring` traz junto `jaraco.classes`, `jaraco.functools`,
`jaraco.context` e `more-itertools` (todos MIT). Em cada sistema, puxa ainda
o acesso ao chaveiro de lá: no Linux, `SecretStorage` (BSD-3), `jeepney`
(MIT) e `cryptography` (Apache-2.0 ou BSD-3); no Windows, `pywin32-ctypes`
(BSD-3). No macOS fala direto com o Keychain, sem pacote a mais.

Na interface, o encaixe de painéis da bancada usa o **dockview-core** 8.8.3
(MIT), copiado para `frontend/vendor/dockview-core-8.8.3/` com a licença ao
lado. Vai junto do código, e não por CDN, para o app funcionar sem internet.
Para atualizar, troque a pasta inteira e o `<script>` em `index.html`.

As cores escuras da interface seguem a escala de cinzas do tema escuro do
**Spectrum**, o sistema de design aberto da Adobe (Apache-2.0). Só os valores
de cor foram aproveitados; nenhum arquivo do Spectrum vai no projeto.

O OCR usa o **Tesseract** (Apache-2.0), chamado como programa externo:
instalado na imagem Docker, ou pela própria pessoa, sem Docker.

Para gerar o pacote do PyPI, o build usa o **hatchling** e o
**hatch-fancy-pypi-readme** (os dois MIT). Rodam só na hora de gerar o pacote
e não vão dentro dele.

### O aplicativo (instaladores)

O `.dmg` e o `.exe` ([packaging/](../packaging/README.md)) levam dentro, além
das dependências acima:

| O quê | Licença | Observação |
| ----- | ------- | ---------- |
| Python e Tcl/Tk (a janela do app) | PSF, BSD | |
| Bootloader do **PyInstaller** | GPL-2.0 com exceção | A exceção permite distribuir o app empacotado sob qualquer licença. O PyInstaller em si só roda no build |
| **Tesseract** | Apache-2.0 | Com as bibliotecas de que depende (Leptonica e as de imagem e compressão do Homebrew ou da UB Mannheim) |
| Idioma português do **tessdata_fast** | Apache-2.0 | |

O ícone é desenhado no build com o **Pillow** (licença MIT-CMU), que não vai
dentro do app.

A janela do app é Tk, e não um ícone na barra de menus, por causa desta
página: as bibliotecas de ícone de bandeja para Python (pystray e parecidas)
são LGPL ou GPL.

**Pendente:** listar a licença de cada biblioteca que vai junto com o
Tesseract (variam com a versão do Homebrew e do instalador da UB Mannheim) e
incluir os textos das licenças dentro do app.

O caminho mais comum para OCR em Python, o `ocrmypdf` (MPL-2.0), ficou de
fora porque depende do **Ghostscript**, que é AGPL. É a mesma armadilha
descrita abaixo, só que escondida numa dependência de sistema.

A escrita de EPUB não usa biblioteca nenhuma: o pacote é montado com o
`zipfile` da biblioteca padrão. Foi decisão consciente, pelos dois motivos
abaixo.

## A armadilha do AGPL

As duas bibliotecas mais populares para este tipo de trabalho são **AGPL-3.0**:

- **PyMuPDF** (`fitz`) — extração de PDF. É mais rápida e mais precisa que
  `pdfminer.six`, especialmente em layouts complicados.
- **EbookLib** — leitura e escrita de EPUB. Resolveria boa parte de
  `epub_write.py` e `epub_read.py`.

A AGPL é uma licença copyleft forte: um projeto que depende delas precisa ser
distribuído sob AGPL também. Para um aplicativo local isso costuma ser aceitável,
mas tem duas consequências concretas:

1. **Ninguém pode usar seu código num produto fechado.** Isso elimina boa parte
   das contribuições vindas de empresas.
2. **A cláusula de rede.** Se alguém hospedar o Interlinear como serviço, precisa
   oferecer o código-fonte aos usuários. Se um dia você quiser oferecer uma
   versão hospedada paga, a AGPL molda esse caminho.

Nada disso é ruim em si — a AGPL existe exatamente para garantir essas coisas.
Mas é uma decisão de projeto, não um detalhe técnico, e merece ser tomada de
propósito.

## Se você quiser trocar

`pdfminer.six` é bom, mas o PyMuPDF é melhor em PDFs difíceis. Se a qualidade da
extração virar o gargalo, a troca vale a pena. O isolamento em
`core/pdf_extract.py` existe para isso: só aquele arquivo precisa mudar, porque
o resto do sistema conhece apenas a lista de `Block`.

Ao fazer a troca, **mude a licença do projeto para AGPL-3.0** e deixe isso
explícito no README. Não é opcional.

Um meio-termo possível: manter os dois extratores e escolher em tempo de
execução, distribuindo o PyMuPDF como extra opcional. Funciona, mas a fronteira
legal de "extra opcional" é discutível, então na dúvida consulte alguém que
entenda do assunto antes de distribuir assim.

## Fontes

A interface carrega a **Literata** do Google Fonts, sob SIL Open Font License,
que permite uso e redistribuição livres. Para que o app funcione sem internet,
baixe os arquivos da fonte para `frontend/assets/` e troque o `@import` no topo
de `styles.css` por uma regra `@font-face` local.
