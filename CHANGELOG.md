# Changelog

Todas as mudanças relevantes do Interlinear ficam aqui. O formato segue o
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), e as versões
seguem o [Versionamento Semântico](https://semver.org/lang/pt-BR/).

A seção de cada versão vira o texto do GitHub Release (veja
[docs/release.md](docs/release.md)).

## [Unreleased]

### Adicionado

- **Enviar ao Kindle.** Exportar → **Enviar ao Kindle…** manda o EPUB
  (original, traduzido ou bilíngue) por e-mail para o seu Kindle, sem baixar o
  arquivo. Os Kindles ficam numa lista com nome em Configurações, com o passo
  a passo para aprovar o remetente na Amazon ([docs/kindle.md](docs/kindle.md)).
- Envio pelo seu e-mail (SMTP com TLS), com servidor e porta prontos para
  Gmail, iCloud e Yahoo. A senha de app fica no chaveiro do sistema
  (dependência nova: `keyring`); no Docker, vem de
  `INTERLINEAR_SMTP_PASSWORD`. Outlook.com e Hotmail não entram: a Microsoft
  não aceita mais senha no SMTP.
- Painel **Envios ao Kindle**, com os envios de cada livro que o servidor de
  e-mail aceitou. Se a Amazon recusar o arquivo, quem avisa é ela, por e-mail.
- O EPUB é conferido antes de sair do app (estrutura, manifesto, XHTML,
  metadados, imagens e tamanho). No envio ao Kindle, um problema grave
  bloqueia; no download comum, aparece só como aviso.

## [0.2.0] - 2026-12-09

O Interlinear sem Docker: aplicativo para macOS e Windows, pacote no PyPI e
login do Claude separado do da máquina.

### Adicionado

- O Interlinear pode ser instalado como pacote Python, fora do Docker: o
  comando `interlinear` sobe o app em `127.0.0.1` (na porta 8000 ou na
  próxima livre) e abre o navegador. Os dados ficam na pasta de dados de
  aplicativo de cada sistema. O Docker continua funcionando como antes.
- Pacote no PyPI, `interlinear-epub` (o nome `interlinear` já era de outro
  projeto): `uv tool install interlinear-epub` instala o comando
  `interlinear`. Cada versão é publicada pelo mesmo pipeline das imagens.
- Sem Docker, a mensagem de quando falta o Tesseract diz como instalá-lo em
  cada sistema, e no Windows ele também é procurado onde o instalador o põe.
- Aplicativo para macOS (chip Apple) e Windows: `.dmg` e instalador `.exe`
  em cada versão, com o OCR dentro, sem precisar de terminal nem de Docker.
  Uma janelinha mostra que o app está aberto, com "Abrir no navegador",
  "Pasta dos livros" e "Sair"; abrir de novo só volta ao navegador. Sem
  assinatura paga: na primeira abertura, o sistema pede uma confirmação (o
  README ensina).
- Claude pela assinatura fora do Docker: o botão "Entrar com a conta Claude"
  abre o login oficial do Claude Code numa janela de terminal, e o login fica
  numa pasta do Interlinear, separado do Claude Code que a pessoa usa no
  terminal. "Sair desta conta" desloga só o Interlinear.

### Alterado

- O pacote do backend passou de `app` para `interlinear`
  (`backend/interlinear/`). Quem usa o conversor como biblioteca troca
  `from app.core...` por `from interlinear.core...`.
- Fora do container, os endereços padrão do Ollama e do LM Studio são
  `localhost`. No container continuam em `host.docker.internal`, agora
  definidos no `Dockerfile`.

## [0.1.0] - 2026-12-06

Primeira versão pública.

### Adicionado

- Importação de PDF com texto nativo, PDF escaneado (OCR com Tesseract, só nas
  páginas que precisam) e EPUB, em segundo plano, com opções, progresso e um
  resumo do que foi encontrado.
- Reconstrução de capítulos, títulos e parágrafos a partir das pistas
  tipográficas do PDF, descartando cabeçalhos correntes e números de página.
- Itálico, negrito, imagens, notas de rodapé (inclusive as que continuam na
  página seguinte), tabelas e páginas de duas colunas.
- Etapas separadas de conversão e de tradução, com o original sempre guardado
  ao lado da tradução e traduções desatualizadas refeitas sob demanda.
- Marcação dos trechos que a conversão provavelmente errou (parágrafo
  partido, cabeçalho ou número de página que escapou, título longo demais,
  capítulo curto), com a evidência e a contagem por capítulo.
- Revisão da conversão por IA: o modelo propõe uma operação de uma lista
  fechada (juntar, trocar o tipo, apagar, corrigir o texto...) para cada
  trecho duvidoso, e cada proposta é conferida contra o livro antes de virar
  sugestão. Sugestões no próprio bloco e num painel, com aplicar e rejeitar,
  uma a uma ou em grupo por confiança.
- Revisão visual: a página do PDF vai como imagem para um modelo com visão,
  que aponta texto que sumiu na extração, letra trocada pelo OCR e título
  extraído como parágrafo.
- Modo automático da revisão (opcional): aplica sozinho as correções de baixo
  risco acima de um limite de confiança, com desfazer, e pode começar assim
  que a importação de um PDF termina.
- Editor bloco a bloco com salvamento automático: apagar, juntar e inserir
  blocos, com prévia ao vivo gerada pelo mesmo código da exportação.
- Bancada com painéis encaixáveis (arrastar, agrupar em abas, soltar como
  janela) e áreas de trabalho prontas ou salvas: Padrão, Foco no texto,
  Prévia lado a lado e Tipografia.
- Painel com a página do PDF original, que destaca o bloco selecionado e leva
  ao bloco com um clique na página.
- Texto editado já formatado (itálico, negrito, sobrescrito, subscrito), com
  barra de ferramentas, atalhos e desfazer/refazer.
- Estilos de parágrafo (prontos e do usuário) e ajuste por bloco, aplicados
  igualmente na prévia e no EPUB, com painéis Propriedades, Parágrafo,
  Caractere e Estilos de parágrafo.
- Espaço entre blocos ajustável por uma alça, separador de cena, linha em
  branco e quebra de página.
- Tradução com OpenAI, Anthropic, Google Gemini, endpoints compatíveis
  (OpenRouter, DeepSeek, Groq), Ollama e LM Studio, com glossário, idiomas e
  provedor por livro.
- Claude pela assinatura, pelo Claude Code dentro do container (experimental),
  com painel de conexão nas configurações.
- Seletor de modelo com busca, que lista os modelos do serviço antes de salvar.
- Livro bilíngue parágrafo a parágrafo: o original, menor e em itálico, antes
  de cada parágrafo traduzido.
- Tradução alinhada frase a frase: cada parágrafo traduzido frase por frase,
  com o resumo do alinhamento por livro. Por enquanto, a exportação desse
  formato sai igual à do bilíngue parágrafo a parágrafo.
- Exportação em EPUB 3, com a tradução, com o original ou bilíngue.
- Imagens Docker publicadas no GitHub Container Registry (amd64 e arm64), com e
  sem o Claude Code.

### Segurança

- API local protegida contra DNS rebinding e CSRF (checagem de `Host` e
  `Origin`).
- Chaves de API nunca devolvidas inteiras pela API; arquivo de chaves só
  legível pelo dono; container roda sem privilégios.

[Unreleased]: https://github.com/LucasAzevedoCosta/interlinear/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/LucasAzevedoCosta/interlinear/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/LucasAzevedoCosta/interlinear/releases/tag/v0.1.0
