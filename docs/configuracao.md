# Configuração

Com Docker, tudo se configura por variáveis num arquivo `.env` ao lado do
`compose.yaml`. Instalado sem Docker, as mesmas variáveis valem no ambiente
de quem roda o comando `interlinear` (veja "Sem Docker", abaixo).
O [`.env.example`](../.env.example) traz todas, comentadas: copie para `.env`
e preencha só o que for usar.

```bash
cp .env.example .env
docker compose up -d     # recria o container com os valores novos
```

## Variáveis

| Variável                    | Para quê                                          |
| --------------------------- | ------------------------------------------------- |
| `INTERLINEAR_IMAGE_TAG`     | `latest` (padrão) ou `claude`, a imagem com o Claude Code |
| `INTERLINEAR_WITH_CLAUDE`   | `1` inclui o Claude Code ao construir do código (`--build`) |
| `INTERLINEAR_PORT`          | Porta no seu computador (padrão `8000`; sem Docker, se estiver ocupada, a próxima livre) |
| `INTERLINEAR_ALLOWED_HOSTS` | Nomes extras aceitos no `Host`, separados por vírgula (`*` desliga a checagem) |
| `INTERLINEAR_OPENAI_KEY`    | Chave da OpenAI, tem prioridade sobre a salva     |
| `INTERLINEAR_ANTHROPIC_KEY` | Idem, Anthropic                                   |
| `INTERLINEAR_GOOGLE_KEY`    | Idem, Google                                      |
| `INTERLINEAR_COMPAT_KEY`    | Idem, endpoint compatível (OpenRouter etc.)       |
| `INTERLINEAR_SMTP_PASSWORD` | Senha de app do [envio ao Kindle](kindle.md) por SMTP, tem prioridade sobre a guardada no chaveiro. No Docker é o único jeito |
| `INTERLINEAR_GOOGLE_CLIENT_ID` | Fora do Docker, para usar outro cliente OAuth do Google no "Entrar com Google" |
| `INTERLINEAR_GOOGLE_CLIENT_SECRET` | Fora do Docker, o secret desse outro cliente, se o Google tiver dado um |
| `INTERLINEAR_OLLAMA_URL`    | Endereço padrão do Ollama (no container, `host.docker.internal:11434`) |
| `INTERLINEAR_LMSTUDIO_URL`  | Endereço padrão do LM Studio (no container, `host.docker.internal:1234`) |
| `INTERLINEAR_DATA_DIR`      | Pasta dos projetos e preferências (no container, `/data`) |
| `INTERLINEAR_LOG_LEVEL`     | `DEBUG` para ver o que o extrator decidiu         |
| `INTERLINEAR_OCR_LANGS`     | Idiomas do OCR (padrão `por+eng`; só os instalados na imagem valem) |

Usar as variáveis de ambiente evita gravar chave nenhuma em disco.

## Construir a partir do código

Em vez de baixar a imagem publicada, dá para construí-la você mesmo:

```bash
git clone https://github.com/LucasAzevedoCosta/interlinear.git
cd interlinear
docker compose up -d --build
```

O primeiro build leva alguns minutos. Com `INTERLINEAR_WITH_CLAUDE=1` no
`.env`, a imagem construída inclui o Claude Code. Para modificar o código,
veja o [CONTRIBUTING.md](../CONTRIBUTING.md).

## Dados

Projetos e preferências (inclusive as chaves de API salvas pela tela) ficam no
volume `interlinear-data`, montado em `/data` no container. Sobrevivem a
atualizações e rebuilds; `docker compose down -v` apaga tudo.

O login do Claude Code fica no volume `interlinear-claude`.

## Sem Docker

Instalado com `uv tool install interlinear-epub`, o comando `interlinear`
sobe o app em `127.0.0.1` e abre o navegador. Opções: `--port` escolhe a
porta (só ela; sem `--port`, a 8000 ou a próxima livre), `--no-browser` não
abre o navegador, `--version` mostra a versão.

Os dados ficam na pasta de dados do sistema, ou em `INTERLINEAR_DATA_DIR`:

| Sistema | Pasta |
| ------- | ----- |
| macOS | `~/Library/Application Support/Interlinear` |
| Linux | `~/.local/share/interlinear` (ou `$XDG_DATA_HOME/interlinear`) |
| Windows | `%LOCALAPPDATA%\Interlinear` |

Desinstalar (`uv tool uninstall interlinear-epub`) não apaga essa pasta. O
login do Claude Code do Interlinear fica dentro dela, em `claude/`
([docs/provedores.md](provedores.md)).

O OCR usa o Tesseract instalado no sistema (o README diz como instalar). No
Windows, o Interlinear também o procura onde o instalador o põe
(`C:\Program Files\Tesseract-OCR`). Para outros idiomas, instale os
pacotes de idioma do Tesseract e ajuste `INTERLINEAR_OCR_LANGS`.

Ollama e LM Studio são procurados em `localhost`. Não há opção para expor o
app na rede: para isso, use o Docker (abaixo).

## IA local

Sem Docker, o Interlinear acha o Ollama e o LM Studio em `localhost`, sem
configurar nada.

No Docker, o container alcança o Ollama e o LM Studio do seu computador por
`host.docker.internal`, já configurado. O LM Studio precisa estar servindo na
rede (opção *Serve on Local Network*), não só em `localhost`.

## Expor na rede local

Por padrão a porta é publicada só em `127.0.0.1`: nada responde na rede. Para
abrir, troque a linha de `ports` do `compose.yaml` por `"8000:8000"` e liste o
IP ou o nome da máquina em `INTERLINEAR_ALLOWED_HOSTS`. Leia antes o
[SECURITY.md](../SECURITY.md): as chaves de API ficam acessíveis a quem
alcançar o app.

## OCR em outros idiomas

A imagem traz o Tesseract com português e inglês. Para outro idioma, acrescente
o pacote `tesseract-ocr-<código>` no `Dockerfile`, reconstrua com
`docker compose up -d --build` e inclua o código em `INTERLINEAR_OCR_LANGS`
(por exemplo `por+eng+spa`).
