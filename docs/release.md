# Como sai uma versão

Uma versão nasce de uma tag `vX.Y.Z`. Empurrar a tag dispara o workflow
[`release.yml`](../.github/workflows/release.yml), que faz o resto sozinho.

## Passo a passo

1. Escolha o número pelo [Versionamento Semântico](https://semver.org/lang/pt-BR/):
   correção muda o último número (`0.1.1`), funcionalidade nova o do meio
   (`0.2.0`). Sufixo (`0.2.0-rc.1`) publica como pré-versão, sem mexer no
   `latest`.
2. Troque a versão nos dois lugares em que ela aparece:
   - `pyproject.toml` (`version = "X.Y.Z"`)
   - `backend/interlinear/main.py` (`version="X.Y.Z"`)
3. No `CHANGELOG.md`, renomeie `## [Unreleased]` para `## [X.Y.Z] - AAAA-MM-DD`,
   abra um `## [Unreleased]` vazio em cima e atualize os links do rodapé.
4. Commit, tag e push:

   ```bash
   git commit -am "chore(release): vX.Y.Z"
   git tag vX.Y.Z
   git push origin main vX.Y.Z
   ```

## O que o pipeline faz

1. Confere que `pyproject.toml`, `main.py` e `CHANGELOG.md` estão na versão da
   tag. Se algum não estiver, para antes de publicar qualquer coisa.
2. Roda os testes na imagem `dev`.
3. Constrói a imagem uma vez por arquitetura (amd64 e arm64) e publica no
   GitHub Container Registry:
   - `ghcr.io/lucasazevedocosta/interlinear:X.Y.Z` e `:latest`
   - `ghcr.io/lucasazevedocosta/interlinear:X.Y.Z-claude` e `:claude`, com o
     Claude Code
4. Cria o GitHub Release com a seção da versão no CHANGELOG, as instruções de
   instalação e o digest de cada imagem.
5. Monta o aplicativo no macOS e no Windows ([packaging/](../packaging/README.md)),
   confere que ele abre, faz OCR com o Tesseract embutido e exporta, e anexa o
   `.dmg` e o `.exe` ao GitHub Release.
6. Gera o pacote (`interlinear-epub`, wheel e sdist), confere a instalação
   num Python limpo, publica no [PyPI](https://pypi.org/project/interlinear-epub/)
   e anexa os arquivos ao GitHub Release. Só roda se os passos anteriores
   passaram.

Para publicar de novo uma tag que já existe (depois de um erro no pipeline,
por exemplo), rode o workflow **Release** pela aba **Actions** informando a tag.

## Primeira publicação

### PyPI

O nome `interlinear` já é de outro projeto no PyPI: o pacote é publicado como
**`interlinear-epub`** (o comando e o pacote Python continuam `interlinear`).

A publicação usa **Trusted Publishing**: o PyPI confia no workflow deste
repositório, sem token guardado no GitHub. Antes da primeira tag com o PyPI,
uma vez só:

1. Entre no [PyPI](https://pypi.org) e abra **Your projects → Publishing →
   Add a new pending publisher** (o projeto ainda não existe).
2. Preencha: projeto `interlinear-epub`, dono `LucasAzevedoCosta`,
   repositório `interlinear`, workflow `release.yml`, ambiente `pypi`.
3. No GitHub, **Settings → Environments → New environment**, nome `pypi`.
   Dá para exigir aprovação manual antes de cada publicação.

Sem isso, o job **Publica no PyPI** falha, mas as imagens e o GitHub Release
já terão saído. Depois de configurar, rode o workflow **Release** de novo pela
aba **Actions** com a mesma tag. O pipeline refaz as imagens sem problema, e
no PyPI pula o que já tiver subido.

Uma versão publicada no PyPI não pode ser substituída, só retirada
(*yank*). Corrigir um erro é sair uma versão nova.

### ghcr.io

O pacote no ghcr.io nasce **privado**. Depois da primeira release, abra
**Packages → interlinear → Package settings** no GitHub e mude a visibilidade
para **Public**. Sem isso, `docker compose up -d` não consegue baixar a imagem
para quem não tem acesso ao repositório.
