# Provedores de IA

O Interlinear traduz com o provedor que você cadastrar em **Configurações**.
Cada livro pode ter o seu (painel "Tradução deste livro"); sem isso, vale o
provedor ativo.

| Tipo | Como cobra | Precisa de |
|------|------------|------------|
| OpenAI | por token, na sua conta da API | chave de API |
| Anthropic | por token, na sua conta da API | chave de API |
| Google Gemini | por token (tem camada gratuita) | chave de API |
| Endpoint compatível (OpenRouter, DeepSeek, Groq…) | por token, no serviço | chave de API e endereço |
| LM Studio, Ollama | nada: roda na sua máquina | o programa aberto, com um modelo |
| **Claude pela assinatura** (experimental) | sai dos limites do seu plano Pro ou Max | imagem `claude` e login no container |

## Escolhendo um modelo

Para tradução literária, o custo é dominado pelo volume: um romance de 100 mil
palavras gasta na casa de 250 a 400 mil tokens de entrada e outro tanto de
saída. Compensa testar um capítulo em dois ou três modelos e comparar antes de
soltar o livro inteiro. Estimativas de custo por modelo estão no
[guia](guia.md#6-o-essencial-sobre-conversão-e-custos).

O campo **Modelo** busca a lista no próprio serviço assim que há chave (ou
direto, nos locais), sem precisar salvar antes: os mais novos vêm primeiro,
com nome e data quando o serviço informa, e modelos que não traduzem
(embeddings, áudio, imagem) ficam de fora. Digite para filtrar; um nome fora
da lista também vale, se o serviço aceitar.

Modelos locais (LM Studio, Ollama) não têm custo por token e mantêm o texto na
sua máquina, ao preço de mais tempo de processamento. Num Mac com Apple
Silicon, um modelo de 12B a 14B em 4 bits é um bom ponto de partida (detalhes
no [guia](guia.md#4-rodar-ia-local-num-mac)).

A revisão visual da conversão manda a imagem da página, então pede um modelo
com visão ([conversao.md](conversao.md)).

## Glossário

Em **Configurações → Glossário**, um par por linha:

```
Shire = Condado
Baggins = Bolseiro
```

O glossário vai em todo lote enviado ao modelo, e é o que mantém nomes e
termos iguais do começo ao fim do livro.

## Claude pela assinatura (experimental)

Traduz usando o seu plano Claude Pro ou Max, sem chave de API e sem cobrança
por token: o uso sai dos limites do plano, como o uso do próprio Claude.

### Como funciona

O Interlinear não fala com a API da Anthropic. Ele roda o **Claude Code**
oficial, instalado e logado por você, em modo não interativo (`claude -p`), e
lê a resposta. O Interlinear nunca vê nem guarda o token do seu login.

Cada chamada roda isolada:

- com o prompt de tradução do Interlinear no lugar do prompt do Claude Code;
- sem ferramentas (`--tools ""`): o modelo só lê e responde;
- sem as suas configurações, hooks, servidores MCP e skills;
- numa pasta temporária vazia, sem `CLAUDE.md`;
- sem `ANTHROPIC_API_KEY` no ambiente, para a CLI não cair na cobrança por
  token;
- com o login do Interlinear (`CLAUDE_CONFIG_DIR`), nunca o do Claude Code
  que você usa no terminal (veja "Instalado no computador", abaixo).

Antes do primeiro lote de cada tradução, o Interlinear confere com
`claude auth status` que a CLI está logada **com a conta Claude** (e não com
uma chave de API). "Testar conexão" mostra o plano.

### Entrar na conta

**Configurações** é uma página (`#/configuracoes`), e a primeira seção dela é
**Claude pela assinatura**: diz se a conta está conectada, em que plano, até
quando vale o login e quando foi a última leitura, com um botão **Verificar
agora**. Ela fica sempre à vista, independente do provedor selecionado.

No Docker, o login é feito pelo próprio container, pela aba Exec do Docker
Desktop (abaixo). Instalado no computador, pelo botão **Entrar com a conta
Claude**. A seção mostra o caminho de cada caso e avisa sozinha quando a conta
entrar.

A lista de provedores repete o estado numa bolinha ao lado do modelo
("conectado" / "não conectado"), para dar para ver sem rolar a página.

### Como ativar

1. Use a imagem que traz o Claude Code (~350 MB a mais): no arquivo `.env` ao
   lado do `compose.yaml`, ponha `INTERLINEAR_IMAGE_TAG=claude` e rode
   `docker compose up -d`. Construindo do código, ponha
   `INTERLINEAR_WITH_CLAUDE=1` e rode `docker compose up -d --build`.
2. Abra **Configurações**: a seção **Claude pela assinatura**, no alto, diz
   se o Claude Code está logado.
3. Se não estiver, entre **uma vez**: no Docker Desktop, abra
   **Containers → interlinear → aba Exec** e rode `claude auth login` (ou,
   num terminal, `docker exec -it interlinear claude auth login`). Escolha a
   conta Claude, autorize na página da Anthropic e cole o código que ela
   mostrar de volta no Exec.
4. A seção confere sozinha a cada poucos segundos e mostra "Conectado ao
   Claude, plano …" quando você entrar.

O login fica no volume `interlinear-claude` (pasta `/claude`, via
`CLAUDE_CONFIG_DIR`) e sobrevive a rebuilds. `docker compose down -v` apaga o
login junto com os dados. O Claude Code não se atualiza sozinho dentro do
container: reconstruir a imagem traz a versão nova.

### Instalado no computador, sem Docker

Com o Interlinear instalado como pacote (comando `interlinear`), o Claude Code
é o que estiver instalado na máquina, e o login é **separado** do seu:

- o Interlinear roda o `claude` sempre com `CLAUDE_CONFIG_DIR` numa pasta
  dele, dentro da pasta de dados (no macOS,
  `~/Library/Application Support/Interlinear/claude`). Um `CLAUDE_CONFIG_DIR`
  ou um `CLAUDE_CODE_OAUTH_TOKEN` que você tenha no ambiente não valem para
  ele;
- no macOS, o Claude Code guarda a credencial no Keychain com uma entrada por
  pasta: sair da conta pelo Interlinear não desloga o `claude` que você usa
  no terminal. Ainda não foi conferido no Windows e no Linux.

Para entrar, **Configurações → Claude pela assinatura → Entrar com a conta
Claude**. O botão abre uma janela de terminal desta máquina rodando o
`claude auth login` oficial, já com a pasta do Interlinear; o Claude Code abre
a página da Anthropic no navegador e, depois de autorizar, a seção mostra
"Conectado". Quem prefere fazer à mão encontra o comando completo em
**Prefiro fazer pelo terminal**. **Sair desta conta** desloga só o
Interlinear.

Se o Claude Code não estiver instalado, a seção diz onde baixar
(claude.com/claude-code).

**Por que o login não é feito dentro da página do Interlinear?** Porque aí o
Interlinear teria de repassar o link e o código de autorização, e a Anthropic
proíbe que terceiros ofereçam o login do Claude.ai ou intermediem credenciais.
O login acontece só no Claude Code, pelo fluxo da Anthropic: no Exec do
container, ou na janela de terminal que o botão abre, que é sua, como um
atalho na área de trabalho. A página só lê o `claude auth status` (logado,
plano, validade), nunca o token.

### Cadastro

Em **Configurações → Adicionar provedor**, escolha "Claude pela assinatura".
Não há chave nem endereço. O modelo é um apelido: `haiku` (mais rápido e
econômico), `sonnet` (o padrão) ou `opus`, que aparecem como opções.

### Limites do plano

- Cada lote leva de 2 a 4 segundos a mais que pela API: a CLI abre um
  processo novo por chamada.
- Um romance de 100 mil palavras gasta na casa de 250 a 400 mil tokens de
  entrada e outro tanto de saída. No Pro, isso provavelmente passa da janela
  de uso de 5 horas; no Max, há mais folga. A Anthropic não publica os
  números exatos.
- Quando o limite acaba, a tradução **pausa** em vez de falhar: a barra de
  progresso mostra "Limite do plano atingido. Continua às HH:MM", e os lotes
  continuam sozinhos quando a janela renova. Se a CLI não disser a hora, o
  Interlinear tenta de novo a cada 10 minutos. Parar a tradução funciona
  durante a pausa.
- Deixe **Pedidos simultâneos** em 1 ou 2: mais que isso só gasta a janela
  mais rápido.

### Riscos

As regras da Anthropic para o uso programático da assinatura mudaram várias
vezes em 2026. A página
[Legal and compliance do Claude Code](https://code.claude.com/docs/en/legal-and-compliance)
(lida em novembro de 2026) diz que:

- terceiros não podem oferecer login do Claude.ai nem "route requests through
  Free, Pro, Max, or Ultra plan credentials on behalf of their users";
- terceiros não podem coletar nem guardar o token do login;
- isso não impede "an end user from signing in to the unmodified Claude Code
  binary with their own Claude subscription";
- os limites do plano pressupõem "ordinary, individual usage", e a Anthropic
  pode agir sem aviso.

O Interlinear segue o caminho que a página permite: chama o binário oficial,
sem modificação, logado por você, e nunca toca no token. Ainda assim, traduzir
um livro inteiro em lote é um uso pesado, e a leitura das regras é sua. O
risco prático é a Anthropic restringir a conta. Na dúvida, use a chave de API
(provedor Anthropic).
