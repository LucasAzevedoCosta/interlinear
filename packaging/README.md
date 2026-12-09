# Aplicativo (instaladores)

O Interlinear empacotado para quem não usa terminal: `.dmg` para macOS com
chip Apple e instalador `.exe` para Windows, com Python, as bibliotecas e o
Tesseract (OCR) dentro. Quem gera é o workflow
[`instaladores.yml`](../.github/workflows/instaladores.yml), a cada tag, e
anexa os dois ao GitHub Release.

## O que tem aqui

| Arquivo | Para quê |
| ------- | -------- |
| `entry.py` | Ponto de entrada do app: chama `interlinear.desktop` |
| `interlinear.spec` | Receita do PyInstaller |
| `make_icons.py` | Desenha o ícone (`.icns`, `.ico`) em `build/` |
| `bundle_tesseract.py` | Monta o Tesseract embutido em `build/tesseract/` |
| `macos/make_dmg.sh` | Monta o `.dmg` |
| `windows/interlinear.iss` | Instalador do Windows (Inno Setup) |

`build/` e `dist/` são gerados e ficam fora do git.

## O app

`backend/interlinear/desktop.py` faz o que o comando `interlinear` faz, mais
o que quem abre um app com duplo clique precisa:

- uma janelinha com **Abrir no navegador**, **Pasta dos livros** e **Sair**.
  Fechar a janela encerra o app; sem ela, fechar a aba do navegador deixaria
  o servidor rodando escondido;
- abrir de novo não sobe um segundo servidor: só abre o navegador;
- o Tesseract de dentro do app, com inglês e português;
- o PATH do terminal da pessoa, para achar o Claude Code: aberto pelo Finder,
  o app herdaria um PATH mínimo;
- a saída vai para `interlinear.log`, na pasta de dados.

A janela é Tk (biblioteca padrão), e não um ícone na barra de menus: as
bibliotecas de ícone de bandeja são LGPL ou GPL ([licenças](../docs/licencas.md)).

`--no-window` roda sem a janela, até o processo ser encerrado: é como a CI
confere o app, numa máquina sem tela.

## Montar na própria máquina

Só no sistema de destino (o PyInstaller não gera app de um sistema para
outro), com Python 3.12 **com Tk**:

```bash
# macOS
brew install tesseract dylibbundler
# Windows (PowerShell como administrador)
choco install tesseract innosetup -y

python -m pip install . pyinstaller pillow
python packaging/make_icons.py
python packaging/bundle_tesseract.py
pyinstaller --noconfirm --distpath dist/app --workpath build/pyinstaller packaging/interlinear.spec

# macOS
sh packaging/macos/make_dmg.sh 0.2.0
# Windows
set INTERLINEAR_VERSION=0.2.0
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\windows\interlinear.iss
```

Os instaladores saem em `dist/instaladores/`. Para conferir o app montado:

```bash
INTERLINEAR_SMOKE_ARGS=--no-window INTERLINEAR_SMOKE_REQUIRE_OCR=1 \
  python -I tests/instalacao_smoke.py dist/app/Interlinear.app/Contents/MacOS/Interlinear
python -m pip install reportlab
python tests/app_ponta_a_ponta.py dist/app/Interlinear.app/Contents/MacOS/Interlinear
```

## O Tesseract embutido

`bundle_tesseract.py` parte do Tesseract instalado na máquina de build:

- **macOS:** o do Homebrew. O `dylibbundler` copia as bibliotecas dele para
  `libs/` e troca os caminhos do Homebrew por `@executable_path/libs/`, para
  rodar num Mac sem Homebrew. Tudo é assinado de novo, "ad hoc".
- **Windows:** o do instalador da UB Mannheim, com as DLLs ao lado.

Idiomas: `eng` e `osd` do próprio Tesseract, e `por` do
[tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) 4.1.0. No
fim, o script roda o binário montado com `--list-langs`: se faltou uma
biblioteca, o build para ali.

Outros idiomas no app: acrescente o código em `LANGS`.

## Sem assinatura paga

O app **não** é assinado com certificado pago (decisão de 2026-12-09):

- **macOS:** o PyInstaller assina "ad hoc", que é gratuito e é o mínimo para
  rodar num Mac com chip Apple. Na primeira abertura aparece *"A Apple não
  pôde verificar se “Interlinear” está livre de malware…"*; a pessoa clica
  em **OK**, abre **Ajustes do Sistema → Privacidade e Segurança** e clica em
  **Abrir Mesmo Assim**. Uma vez só. Conferido em 2026-12-09 com o `.dmg`
  baixado do workflow pelo navegador: depois disso, a janelinha e o navegador
  abriram.
- **Windows:** o SmartScreen mostra "O Windows protegeu o computador"; a
  pessoa clica em **Mais informações → Executar assim mesmo**.

Para assinar no futuro (Apple Developer Program e um certificado de
assinatura de código do Windows), o ponto de entrada já existe: a variável
`MACOS_SIGN_IDENTITY` é lida pelo `interlinear.spec` e pelo
`bundle_tesseract.py`. Faltariam a notarização e a assinatura do `.exe`.

## Limitações

- **Mac com processador Intel:** sem `.dmg`. As máquinas macOS do GitHub são
  de chip Apple, e o PyInstaller gera para a arquitetura em que roda. Quem
  tem Mac Intel instala pelo `uv` ou pelo Docker.
- **Linux:** sem instalador; `uv tool install interlinear-epub` ou Docker.
- **Atualização:** não há aviso de versão nova dentro do app. Atualizar é
  baixar o instalador de novo (no Windows, ele substitui a versão anterior;
  no macOS, arrastar para Aplicativos de novo).
