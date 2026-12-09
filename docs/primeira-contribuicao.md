# Sua primeira contribuição

Este guia é para quem nunca contribuiu com o Interlinear, ou nunca contribuiu
com um projeto de código aberto. Vai do zero ao pull request aceito, passo a
passo. As regras do projeto (arquitetura, testes, estilo) estão no
[CONTRIBUTING.md](../CONTRIBUTING.md); aqui está o caminho.

## Dá para ajudar sem programar

Muita coisa útil não pede código:

- **Relatar um PDF que converteu mal.** É a contribuição mais valiosa: cada
  livro tem um jeito diferente de quebrar. Abra uma
  [issue](https://github.com/LucasAzevedoCosta/interlinear/issues/new/choose)
  com o modelo **Conversão de PDF** e anexe uma página do PDF que mostre o
  problema (não precisa do livro inteiro, e evite obras protegidas).
- **Relatar um bug** com o modelo **Bug**: o que você fez, o que esperava e o
  que aconteceu.
- **Melhorar a documentação.** Achou um passo confuso neste guia, no README ou
  em `docs/`? Isso já é um pull request.
- **Testar uma versão nova** e contar como foi com os seus livros e o seu
  provedor de IA.
- **Sugerir uma ideia** com o modelo **Ideia ou melhoria**.

Falhas de segurança são a exceção: não abra issue, siga o
[SECURITY.md](../SECURITY.md).

## O que você precisa

- uma conta no [GitHub](https://github.com);
- o [git](https://git-scm.com/downloads);
- o Docker: [Docker Desktop](https://www.docker.com/products/docker-desktop/)
  no Windows e no Mac, Docker Engine no Linux.

Só isso. Python, Tesseract, as bibliotecas e as ferramentas de teste vêm
dentro do container. Você não instala nada disso no seu computador, e não
deve: o desenvolvimento roda em container. (Quem só usa o Interlinear pode
instalá-lo sem Docker, com o `uv`; para desenvolver, o caminho é este.)

## Escolhendo o que fazer

- Issues marcadas
  [`good first issue`](https://github.com/LucasAzevedoCosta/interlinear/labels/good%20first%20issue)
  foram separadas para quem está chegando: são pequenas e bem delimitadas.
- [`help wanted`](https://github.com/LucasAzevedoCosta/interlinear/labels/help%20wanted)
  são as que precisam de ajuda, de qualquer tamanho.
- Encontrou uma que quer fazer? Comente nela antes de começar ("posso pegar
  esta?"), para duas pessoas não fazerem a mesma coisa.
- Tem uma ideia própria? Se for pequena (um erro de digitação, uma mensagem
  confusa), pode mandar o pull request direto. Se for grande, abra uma issue
  antes para conversar: evita trabalho perdido.

## Passo a passo

### 1. Faça um fork

Um fork é a sua cópia do repositório no GitHub, onde você tem permissão de
escrever. No [repositório](https://github.com/LucasAzevedoCosta/interlinear),
clique em **Fork** e depois em **Create fork**.

### 2. Clone o seu fork

```bash
git clone https://github.com/<seu-usuario>/interlinear.git
cd interlinear
git remote add upstream https://github.com/LucasAzevedoCosta/interlinear.git
```

O `upstream` é o repositório original. Ele serve para trazer as novidades
depois (passo 9).

### 3. Rode os testes

```bash
docker compose run --rm dev pytest
```

A primeira vez constrói a imagem de desenvolvimento e leva alguns minutos.
Tudo deve passar **antes** de você mexer em qualquer coisa. Se algo falhar
aqui, o problema não é seu: abra uma issue contando.

### 4. Crie um branch

Nunca trabalhe direto no `main`. Um branch por assunto, com um nome que diga
o que é:

```bash
git switch -c fix/titulo-longo-demais
```

Prefixos comuns: `fix/` para correção, `feat/` para funcionalidade, `docs/`
para documentação.

### 5. Suba o app e faça a mudança

```bash
docker compose up dev
```

Abra <http://127.0.0.1:8001>. O backend recarrega sozinho quando você salva
um arquivo Python; no frontend, que é JavaScript puro, basta recarregar a
página. O app de desenvolvimento tem os próprios dados, separados do
Interlinear que você usa no dia a dia (porta 8000). Para parar, Ctrl+C.

Onde está cada coisa:

| Pasta | O quê |
| ----- | ----- |
| `backend/interlinear/core/` | Conversão de PDF e EPUB, estilos, exportação. Não depende de IA nem da web |
| `backend/interlinear/ai/` | Provedores, tradução e revisão por IA |
| `backend/interlinear/routes/` | A API HTTP que a interface chama |
| `frontend/` | A interface |
| `tests/` | Os testes, um arquivo por assunto |
| `docs/` | A documentação |

A árvore completa, com o papel de cada arquivo, está no
[guia](guia.md#arquitetura).

### 6. Escreva o teste

- Corrigiu um bug? Escreva um teste que falha sem a sua correção e passa com
  ela. É o que garante que o bug não volta.
- Fez algo novo? Teste o caminho principal e os erros previsíveis.
- Os testes ficam em `tests/`, com nomes em português que descrevem o
  comportamento: `test_titulo_longo_vira_paragrafo`.
- Para rodar só um arquivo, ou só um teste:

  ```bash
  docker compose run --rm dev pytest tests/test_styles.py
  docker compose run --rm dev pytest -k titulo_longo
  ```

- Os testes não acessam a rede nem leem arquivos do projeto: PDFs de teste são
  gerados por código. Veja como os testes vizinhos fazem.

Só mexeu em documentação? Pule este passo.

### 7. Confira o que a CI confere

Formate o código e rode as mesmas verificações que o GitHub vai rodar:

```bash
docker compose run --rm format                     # formata o Python
docker compose run --rm dev ruff check .           # linter
docker compose run --rm dev pytest                 # todos os testes
```

O [CONTRIBUTING.md](../CONTRIBUTING.md#o-que-a-ci-confere) lista também as
duas verificações de segurança, que raramente falham.

### 8. Commit e push

```bash
git add -A
git status                       # confira que só entrou o que você mudou
git commit -m "fix(pdf): título longo demais vira parágrafo"
git push -u origin fix/titulo-longo-demais
```

A mensagem segue o padrão `tipo(escopo): descrição`, em português e em
minúsculas. Os tipos e escopos estão no
[CONTRIBUTING.md](../CONTRIBUTING.md#commits). Não precisa acertar de
primeira: dá para ajustar na revisão.

### 9. Abra o pull request

Depois do push, o GitHub mostra no seu fork o botão **Compare & pull
request**. Preencha o modelo:

- **O que muda:** uma ou duas frases. Se resolve uma issue, escreva
  `Fecha #123` para ela fechar sozinha quando o PR entrar.
- **Por quê:** o problema que isso resolve.
- **Como testei:** os testes novos e o que você conferiu à mão.
- Mexeu na interface? Anexe um print.

Se o `main` andou enquanto você trabalhava, traga as novidades para o seu
branch:

```bash
git fetch upstream
git rebase upstream/main
git push --force-with-lease
```

### 10. Revisão

- A CI roda sozinha no PR. Se ficar vermelha, clique em **Details** para ver o
  que falhou, corrija e faça um novo push no mesmo branch: o PR se atualiza.
- Um mantenedor lê o código inteiro, às vezes com apoio de um LLM, e pode
  pedir mudanças. É normal e não é crítica a você: é como o projeto se mantém
  coerente.
- Responda nos comentários, faça as mudanças com novos commits no mesmo
  branch e avise quando estiver pronto.
- Aprovado, o mantenedor faz o merge. Pronto: você contribuiu com o
  Interlinear.

## Quando algo dá errado

| Sintoma | O que fazer |
| ------- | ----------- |
| `Cannot connect to the Docker daemon` | O Docker não está aberto. Abra o Docker Desktop e espere ele iniciar |
| `port is already allocated` na 8001 | Outro programa usa a porta. Ponha `INTERLINEAR_DEV_PORT=8002` num arquivo `.env` |
| Mudou `requirements*.txt` ou o `Dockerfile` e nada mudou | Reconstrua: `docker compose build dev` |
| `Read-only file system` num teste | O projeto é montado só para leitura. Grave em `tmp_path`, a pasta temporária do pytest |
| A CI reclama de formatação | Rode `docker compose run --rm format` e faça commit do resultado |
| Ficou travado | Pergunte na issue ou no próprio PR. Não existe pergunta boba |

Ao enviar uma contribuição, você concorda que ela seja distribuída sob a
[licença MIT](../LICENSE) do projeto.
