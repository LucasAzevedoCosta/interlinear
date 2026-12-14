# Interlinear

[![CI](https://github.com/LucasAzevedoCosta/interlinear/actions/workflows/ci.yml/badge.svg)](https://github.com/LucasAzevedoCosta/interlinear/actions/workflows/ci.yml)

Transforma um PDF num EPUB de verdade, deixa você arrumar o resultado vendo
como vai ficar no leitor e traduz o livro inteiro com o modelo de IA que você
escolher, inclusive em versão bilíngue.

Roda no seu computador. Nenhum texto sai dele, a não ser para o provedor de
IA que você configurar.

![A bancada traduzindo Alice no País das Maravilhas: capítulos, o original em inglês acima de cada tradução e a prévia do EPUB bilíngue](docs/bancada.png)

## Por que existe

Você tem um livro em PDF e quer lê-lo num Kindle ou Kobo, ou lê-lo no seu
idioma. Os conversores entregam um EPUB com parágrafos partidos, números de
página no meio do texto e capítulos no lugar errado, e não dão onde arrumar.
Os tradutores automáticos tratam o livro como um texto grande, e os nomes
mudam de um capítulo para outro.

O Interlinear junta as duas etapas num lugar só, com um princípio: **o original
nunca é descartado**. Cada parágrafo guarda o texto de origem ao lado da
tradução, e a prévia usa o mesmo código da exportação: o que aparece na tela é
o que vai para o arquivo.

## O que ele faz

- **Converte** PDF com texto, PDF escaneado (OCR) e EPUB, reconstruindo
  capítulos, títulos, parágrafos, itálico, notas de rodapé, tabelas e imagens.
- **Aponta o que provavelmente saiu errado** e, se você quiser, **revisa com
  IA**: o modelo sugere correções, inclusive comparando a imagem da página com
  o texto, e você aceita ou rejeita. Nada muda sem você ver, e tudo se desfaz.
- **Edita** numa bancada de painéis, com a página do PDF original ao lado,
  estilos de parágrafo e espaço entre blocos ajustável.
- **Traduz** com OpenAI, Anthropic, Gemini, OpenRouter e outros compatíveis,
  modelos locais (Ollama, LM Studio) ou a sua assinatura do Claude
  (experimental), com glossário para manter os nomes.
- **Exporta** EPUB 3 com a tradução, com o original ou bilíngue (o original
  menor, antes de cada parágrafo traduzido).

## Instalação

Três caminhos. O **aplicativo** é o mais simples: baixar e abrir. Com
**Docker**, vem tudo incluso, inclusive o Claude Code numa imagem à parte.
**Pelo terminal**, com o `uv`, a instalação é leve, mas o OCR e o Claude Code
são instalados à parte.

### Aplicativo (macOS com chip Apple e Windows)

Baixe na [página da última versão](https://github.com/LucasAzevedoCosta/interlinear/releases/latest),
em **Assets**:

- **macOS:** `Interlinear-…-macOS-AppleSilicon.dmg`. Abra e arraste o
  Interlinear para **Aplicativos**.
- **Windows:** `Interlinear-…-Windows-Setup.exe`. Não pede senha de
  administrador.

O OCR (PDF escaneado) já vem dentro. Ao abrir, o Interlinear aparece no
navegador e uma janelinha fica aberta: fechá-la encerra o app.

**Na primeira vez**, o sistema avisa que não conhece o app. É o aviso de
qualquer app sem assinatura paga da Apple ou da Microsoft, não um problema
encontrado no Interlinear.

**macOS.** Aparece *"A Apple não pôde verificar se “Interlinear” está
livre de malware…"* (em inglês: *"Apple could not verify “Interlinear” is
free of malware…"*). Para liberar, uma vez só:

1. Clique em **OK** (*Done*). Não clique em *Mover para o Lixo*.
2. Abra **Ajustes do Sistema → Privacidade e Segurança** (*System Settings →
   Privacy & Security*).
3. Role até **Segurança** (*Security*), onde aparece que o Interlinear foi
   bloqueado, e clique em **Abrir Mesmo Assim** (*Open Anyway*).
4. Confirme com **Abrir Mesmo Assim** de novo e com a senha ou o Touch ID.

O botão aparece por cerca de uma hora depois da tentativa de abrir; se não
estiver lá, abra o app de novo e volte à tela.

**Windows.** Aparece *"O Windows protegeu o computador"*. Clique em **Mais
informações → Executar assim mesmo**.

Mac com processador Intel e Linux: use o Docker ou o terminal.

### Com Docker

Precisa só do Docker: [Docker Desktop](https://www.docker.com/products/docker-desktop/)
no Windows e no Mac, Docker Engine no Linux. Numa pasta vazia:

```bash
curl -fsSLO https://raw.githubusercontent.com/LucasAzevedoCosta/interlinear/main/compose.yaml
docker compose up -d
```

Abra <http://127.0.0.1:8000>. Só o seu computador acessa: nada responde na
rede local. No Windows sem `curl`, salve o
[compose.yaml](https://raw.githubusercontent.com/LucasAzevedoCosta/interlinear/main/compose.yaml)
pelo navegador.

| Para | Comando |
| ---- | ------- |
| Atualizar | `docker compose pull && docker compose up -d` |
| Ver os logs | `docker compose logs -f` |
| Parar | `docker compose down` |
| Apagar tudo, inclusive os livros | `docker compose down -v` |

### Pelo terminal, sem Docker

Precisa do [uv](https://docs.astral.sh/uv/getting-started/installation/), que
baixa o Python sozinho se você não tiver. Num terminal:

```bash
uv tool install interlinear-epub
interlinear
```

O comando abre o Interlinear no navegador, em <http://127.0.0.1:8000> (ou na
próxima porta livre). Só o seu computador acessa. Para encerrar, Ctrl+C no
terminal. Os livros e as preferências ficam na pasta de dados do sistema (no
macOS, `~/Library/Application Support/Interlinear`).

| Para | Comando |
| ---- | ------- |
| Atualizar | `uv tool upgrade interlinear-epub` |
| Desinstalar | `uv tool uninstall interlinear-epub` (os livros continuam na pasta de dados) |

Para ler **PDF escaneado**, instale também o Tesseract:

| Sistema | Como |
| ------- | ---- |
| macOS | `brew install tesseract tesseract-lang` |
| Linux (Debian, Ubuntu) | `sudo apt install tesseract-ocr tesseract-ocr-por` |
| Windows | o [instalador do Tesseract](https://github.com/UB-Mannheim/tesseract/wiki), marcando o português |

Para traduzir com a **assinatura do Claude**, instale o
[Claude Code](https://claude.com/claude-code) e entre pelo botão em
**Configurações**. O login do Interlinear fica separado do Claude Code que
você usa no terminal ([docs/provedores.md](docs/provedores.md)).

### Configuração

Chaves de API, IA local, Claude pela assinatura e as outras opções estão em
[docs/configuracao.md](docs/configuracao.md) e
[docs/provedores.md](docs/provedores.md), assim como construir a imagem a
partir do código.

## Primeiros passos

1. **Importe o livro.** Escolha **Converter** (PDF em EPUB) ou **Traduzir**
   (EPUB, ou PDF convertido antes). No fim, um resumo mostra o que foi
   encontrado.
2. **Confira a conversão.** Na etapa **Conversão**, os trechos duvidosos vêm
   marcados. Corrija à mão ou use **Revisar com IA**, olhando a prévia ao
   lado. Para só converter, pare aqui: **Exportar EPUB → Original**.
3. **Configure um provedor.** Em **Configurações**, escolha o serviço, cole a
   chave e o modelo. Vale testar um capítulo em dois ou três modelos antes do
   livro inteiro.
4. **Traduza.** Na etapa **Tradução**, clique em **Traduzir** e revise os
   parágrafos. Cada livro guarda os seus idiomas, o provedor e o formato
   (só a tradução ou bilíngue).
5. **Exporte.** **Exportar EPUB → Traduzido** ou **Bilíngue**, e mande para o
   leitor ([como pôr no Kindle](docs/guia.md#para-mandar-um-livro-do-interlinear-para-um-kindle)),
   ou use **Enviar ao Kindle…**, que manda o EPUB por e-mail direto para o
   aparelho ([guia](docs/kindle.md)).

## Documentação

| Para saber | Leia |
| ---------- | ---- |
| Como a bancada funciona: painéis, PDF original, estilos, atalhos | [docs/editor.md](docs/editor.md) |
| Formatos do livro traduzido: só a tradução, bilíngue, frase a frase | [docs/traducao.md](docs/traducao.md) |
| Mandar o livro direto para o Kindle: Google ou SMTP, aprovação na Amazon | [docs/kindle.md](docs/kindle.md) |
| Provedores de IA, escolha de modelo, glossário, Claude pela assinatura | [docs/provedores.md](docs/provedores.md) |
| Variáveis, onde ficam os dados, IA local, OCR em outros idiomas | [docs/configuracao.md](docs/configuracao.md) |
| Por que converter PDF é difícil, a revisão por IA, custos | [docs/conversao.md](docs/conversao.md) |
| O formato EPUB, aparelhos, IA local no Mac, decisões técnicas, arquitetura | [docs/guia.md](docs/guia.md) |
| Licenças das dependências | [docs/licencas.md](docs/licencas.md) |
| O que mudou em cada versão | [CHANGELOG.md](CHANGELOG.md) |

## Limitações conhecidas

A conversão de PDF é uma inferência: o PDF guarda a aparência, não a
estrutura. Os casos que ainda saem errados:

- **PDF escaneado** leva cerca de 1 segundo por página por núcleo e não
  detecta itálico nem negrito.
- **Três colunas ou mais**, ou colunas de larguras muito diferentes, saem fora
  de ordem.
- **Imagens** do PDF só em JPEG e bitmap RGB ou cinza.
- **Itálico e negrito** dependem do nome da fonte ("Times-Italic"); uma fonte
  itálica com nome genérico passa como texto normal.
- **Notas de rodapé sem marcador** e **tabelas com célula de várias linhas**
  ainda entram como texto comum.
- **O EPUB frase a frase** ainda sai como o bilíngue parágrafo a parágrafo
  ([docs/traducao.md](docs/traducao.md)).

A lista completa, e por quê, está em [docs/conversao.md](docs/conversao.md).
Quando a origem é um EPUB, nada disso se aplica: a estrutura já vem pronta.

## Contribuindo

Contribuições são bem-vindas, inclusive de quem nunca contribuiu com código
aberto: relatar um PDF que converteu mal já ajuda.

- **Primeira vez?** O [passo a passo da primeira contribuição](docs/primeira-contribuicao.md)
  vai do fork ao pull request.
- **Regras do projeto:** o [CONTRIBUTING.md](CONTRIBUTING.md) explica o
  ambiente, a arquitetura, os testes e o padrão dos commits.
- **Falha de segurança:** não abra issue; siga o [SECURITY.md](SECURITY.md).

## Licença e direitos autorais

O código é MIT ([LICENSE](LICENSE)), e todas as dependências têm licença
permissiva ([docs/licencas.md](docs/licencas.md)).

Converter e traduzir um livro para uso pessoal é uma coisa; publicar ou
distribuir a tradução é outra, e depende de autorização de quem detém os
direitos. A ferramenta não verifica nada disso: a responsabilidade é de quem
usa.
