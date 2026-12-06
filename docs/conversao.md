# A conversão de PDF: dificuldades, preview e onde a IA entra

Este documento registra por que a conversão de PDF para EPUB é difícil, quais
limitações o Interlinear tem hoje, como o painel de prévia compensa parte delas, e o
que um modelo de IA pequeno poderia resolver — com as contas de quanto isso
custa.

Se você veio parar aqui tentando entender por que o resultado da sua conversão
saiu torto, comece pela seção "Limitações conhecidas".

---

## 1. Por que é difícil: um problema inverso com perda

O PDF não guarda estrutura. Guarda aparência.

O livro nasceu num editor onde cada trecho tinha um rótulo explícito — *isto é
Título 1*, *isto é parágrafo de corpo*, *isto é legenda*. Na exportação para
PDF, esses rótulos são descartados. Sobra a posição de cada caractere numa
folha de tamanho fixo.

Converter de volta é reconstruir uma informação que foi deliberadamente
apagada. Não existe "conversão" no sentido estrito; existe **inferência**. E
inferência erra.

Isso explica por que PDF é o único formato de origem realmente problemático.
Converter EPUB para MOBI, ou DOCX para EPUB, é fácil: a origem já tem a
estrutura marcada, é só traduzir de uma marcação para outra. Só no sentido
`PDF → qualquer coisa` a informação precisa ser deduzida do zero.

### A consequência operacional

**Nada verifica o resultado.** Não há soma de verificação, não há erro de
compilação. Um EPUB terrível abre normalmente em qualquer leitor. O único teste
possível é um humano olhando.

Esse é o motivo de existir o painel de prévia, e o motivo de ele não ser um
enfeite.

---

## 2. Limitações conhecidas

Divididas entre o que é falha de projeto (consertável) e o que é limite da
abordagem.

### Hífen no fim da linha

Quando a linha termina em hífen e a próxima começa com minúscula, é preciso
decidir se o hífen é de quebra de sílaba ("exem-" + "plo") ou da palavra
("guarda-" + "chuva"). `blocks.keeps_hyphen` decide nesta ordem:

1. **O próprio livro.** Se "guarda-chuva" aparece com hífen no meio de alguma
   linha, o hífen fica. Se "excesso" aparece inteiro, junta. Vale para
   qualquer idioma e cobre as ênclises ("disse-lhe") de quem as usa muito.
2. **Regras que não se confundem com sílaba**: ênclise depois de vogal
   acentuada ("fazê-lo", "pô-la"), "-no/-na" depois de som nasal
   ("deram-na", "põe-no"), "-feira" e os prefixos "pré", "pós", "pró",
   "recém", "além", "aquém" e "vice".
3. **Na dúvida, junta**, porque o hífen de quebra é muito mais comum.

```
"exem-" + "plo"     → "exemplo"
"guarda-" + "chuva" → "guarda-chuva"   se o livro escreve assim em outro lugar
"fazê-" + "lo"      → "fazê-lo"
"pe-" + "na"        → "pena"           "-na" solto não é tratado como pronome
```

O que ainda erra: um composto que só aparece quebrado no fim da linha, nunca
inteiro, e não cai nas regras (um "disse-" + "lhe" único no livro, por
exemplo). Um modelo pequeno resolveria o resto (ver seção 5).

### Limites da abordagem heurística

**Os limiares são palpites calibrados em uma fixture sintética.** Os valores em
`core/pdf_extract.py`:

| Constante | Valor | O que faz |
| --------- | ----- | --------- |
| `HEADING_RATIO_H1` | 1.40 | Linha vira título se for 40% maior que o corpo |
| `HEADING_RATIO_H2` | 1.20 | |
| `HEADING_RATIO_H3` | 1.08 | |
| `MAX_HEADING_WORDS` | 18 | Acima disso é texto grande, não título |
| `RUNNING_HEAD_THRESHOLD` | 0.45 | Fração de páginas em que uma linha precisa repetir para ser cabeçalho |
| limiar de quebra | 1.45× | Espaçamento vertical que quebra parágrafo |

Esses números saíram de raciocínio sobre diagramação de livros mais o teste em
`tests/fixtures/livro_teste.pdf` — que é gerado pelo próprio projeto. Isso é
circular: a fixture foi desenhada por quem escreveu o extrator. Livros reais
vão furar pelo menos um desses valores.

O extrator trabalha em **proporção** ao corpo detectado em cada documento, não
em valores absolutos, o que já o torna mais robusto que um conversor genérico.
Mas proporção não resolve tudo.

**Parágrafo que atravessa a quebra de página.** A regra é: só quebra o
parágrafo se a última linha da página terminou em pontuação de fim de frase.
Erra nos dois sentidos:

- diálogo terminando em travessão, sem ponto → é colado indevidamente ao
  parágrafo seguinte;
- frase que por acaso termina no pé da página → parte um parágrafo que
  continuava.

É o erro mais frequente em conversão de livro, e o que a heurística tem menos
chance de acertar sozinha.

**Duas colunas.** Em cada página, `_find_gutter` procura no terço central do
texto o x que menos linhas atravessam. Se sobram pelo menos 4 linhas e 25% da
página de cada lado, e no máximo 20% atravessam, é uma calha. A página é lida
assim:

- coluna esquerda inteira, depois a direita;
- uma linha que atravessa a calha (título largo, número de página) divide a
  página em faixas, lidas de cima para baixo;
- da coluna esquerda para a direita vale a regra da quebra de página: o
  parágrafo continua se a coluna terminou sem ponto final e a direita começa
  sem recuo;
- imagens entram na coluna em que estão.

Página de coluna única mantém a ordem do `pdfminer`, como antes. Poesia e
diálogos curtos não viram duas colunas porque não têm linhas do lado direito.
Não tratado: três colunas ou mais, e colunas de larguras muito diferentes
(uma barra lateral estreita, por exemplo).

**Capitular (drop cap).** A letra grande e decorativa que abre o capítulo
costuma ser um objeto de texto separado no PDF. Tem boa chance de virar um
bloco com um caractere só, e o parágrafo começar na segunda letra. Caso não
testado.

**Livro sem nenhum título.** Boa parte da ficção literária separa seções apenas
com linha em branco ou um ornamento gráfico. Sem título para detectar, o livro
vira um capítulo único. Existe um fallback em `structure.split_into_chapters`
que desce de `heading1` para `heading2` e `heading3`, mas se não há título de
nível nenhum, não há o que fazer automaticamente.

**Notas de rodapé.** `_split_footnotes` procura, em cada página, linhas pelo
menos 10% menores que o corpo, abaixo de todo o texto normal e na metade de
baixo da página. A primeira precisa começar com um marcador (`1`, `*`, `†`,
`‡`, `§`); sem ele, é legenda ou texto em corpo menor e fica como parágrafo.
Cada linha com marcador abre uma nota, as outras continuam a anterior.

- A chamada no texto (caractere menor e acima da linha) vira `<sup>1</sup>`.
- A nota vira um bloco `footnote` com o marcador em `meta.marker`, logo depois
  do parágrafo em que a página termina, e é traduzida como os outros.
- No EPUB, as notas do capítulo vão para o fim dele como
  `<aside epub:type="footnote">`, e cada `<sup>1</sup>` vira um link
  `epub:type="noteref"` para a primeira nota "1" ainda não ligada. Leitores
  com suporte abrem a nota numa janela.
- Tirar as notas antes de agrupar os parágrafos conserta o parágrafo que
  atravessa a página, que antes era partido por elas.

Não tratado: notas sem marcador, notas no pé de uma só coluna em página de
duas colunas, e notas de fim de livro (que já vêm como texto normal num
capítulo "Notas"). EPUBs importados não convertem as notas deles.

**Tabelas.** O pdfminer separa em linhas diferentes trechos na mesma altura
com um vão grande entre eles. `_find_tables` procura 3 ou mais alturas
seguidas com 2 ou mais trechos cada, alinhados em colunas (cada trecho de uma
linha cai numa coluna diferente). Com só 2 células por linha, elas precisam
ser estreitas (menos de 35% da largura do texto), senão são duas colunas de
texto corrido. A detecção roda antes da de colunas, para uma tabela de duas
colunas não ser lida como texto em duas colunas.

A tabela vira um bloco `table` em texto puro, uma linha por linha, células
separadas por ` | `:

```
Peça | Ano | Preço
Mola real | 1945 | 3,50
```

O editor mostra e edita assim, e o prompt do tradutor pede para manter as
linhas e os separadores. No EPUB vira um `<table>`; a primeira linha é
cabeçalho (`<th>`) se estava toda em negrito. Uma linha que perdeu um `|` na
tradução é completada com células vazias. Tabela partida na quebra de página
vira dois blocos, que "Juntar com o próximo" une.

Não tratado: célula com texto em mais de uma linha (a linha de continuação
tem um trecho só e interrompe a tabela), células coladas sem vão (o pdfminer
junta numa linha só) e células mescladas.

**Imagens só nos formatos comuns.** Fotos em JPEG e bitmaps de 8 bits em RGB ou
tons de cinza são extraídos e encaixados entre os parágrafos pela posição na
página. Imagens em CMYK, com paleta, de 1 bit, JPEG 2000 ou JBIG2 são
ignoradas, assim como ornamentos pequenos (menos de 40 pt) e imagens que se
repetem em três páginas ou mais (logotipos, molduras).

**Itálico depende do nome da fonte.** Itálico e negrito viram `<em>` e
`<strong>` a partir do nome da fonte de cada caractere ("Times-Italic",
"MinionPro-It", "Garamond-BoldIt"). Uma fonte itálica com nome que não diz
isso passa como texto normal.

**PDF escaneado.** Uma página sem nenhuma linha de texto e com uma imagem que
cobre pelo menos metade dela (`SCANNED_IMAGE_SHARE`) é uma página escaneada.
`core/ocr.py` renderiza cada uma a 300 dpi com pypdfium2 e passa pelo
Tesseract, que devolve hOCR: cada linha com posição e uma estimativa do
tamanho da letra. Isso vira a mesma lista de `Line` de um PDF com texto, e o
resto do pipeline (parágrafos, títulos, hífen, colunas, notas, tabelas) vale
igual.

- Num PDF misto, só as páginas escaneadas passam pelo OCR, e as linhas delas
  entram no lugar de cada página.
- Um PDF sem texto nenhum passa inteiro, mesmo que as imagens não pareçam
  páginas (há digitalizações que cortam a página em faixas).
- O modo de OCR (`ocr_mode`) é `auto` (o padrão, como acima), `force` (todas
  as páginas, ignorando o texto do PDF, para quando a camada de texto é lixo)
  ou `off`.
- A estimativa de tamanho do Tesseract oscila. Tamanhos até 12% longe do mais
  comum viram o corpo (`BODY_SNAP`), senão cada oscilação partiria o parágrafo.
  Num PDF misto, o corpo do OCR passa a ter o tamanho do corpo do PDF, e os
  títulos mudam na mesma proporção: sem isso, um corpo estimado em 12 contra
  um de 10 viraria título.
- As páginas rodam em paralelo, um Tesseract por núcleo. A renderização de
  uma corre junto com o OCR das outras.
- A imagem de uma página escaneada não vira figura do livro: ela é a própria
  página.
- Idiomas em `INTERLINEAR_OCR_LANGS` (padrão `por+eng`) ou escolhidos na
  importação; os não instalados são ignorados.

Não detecta itálico nem negrito (o Tesseract 4+ não informa a fonte). Sem o
Tesseract instalado, um PDF sem texto nenhum levanta `ValueError` explicando o
que instalar, em vez de produzir um EPUB vazio; num PDF misto, o texto que há
é importado e o resumo da importação lista as páginas que ficaram de fora.

Ficou de fora o `ocrmypdf`, o caminho mais comum: ele depende do Ghostscript,
que é AGPL (ver `docs/licencas.md`).

---

## 3. Como o preview compensa

Todos os problemas acima são **silenciosos**. Nenhum gera exceção, nenhum
impede a exportação. O preview é o mecanismo de erro do sistema.

A chave: cada tipo de erro tem uma assinatura visual que aparece em segundos,
sem que você precise ler o livro. São erros de **forma**, e forma se vê de
relance.

| Erro | Como aparece na prévia |
| ---- | ---------------------- |
| Parágrafo cortado errado | Parágrafo começando com letra minúscula |
| Cabeçalho corrente que escapou | Linha solta com o nome do livro no meio do texto |
| Título falso | Parágrafo em corpo enorme |
| Título não detectado | Capítulo que deveria começar, mas segue em corpo normal |
| Dois capítulos fundidos | Outro título aparece no meio da rolagem |
| Capitular quebrada | Letra sozinha, seguida de parágrafo começando errado |

### O preview usa o gerador real

`routes/projects.preview_chapter` chama `epub_write.chapter_to_xhtml` — a mesma
função da exportação. Não é uma aproximação em HTML feita para a tela.

Isso elimina uma classe inteira de falha: a de "na tela estava certo, no leitor
saiu torto". Se está bom no painel, está bom no arquivo.

### Três visões, três classes de erro

A bancada separa de propósito:

- **Barra colorida na margem** (âmbar / azul / preto) — mostra *onde falta
  trabalho*: não traduzido, traduzido por máquina, revisado por humano.
- **Original acima de cada campo** — pega erros de *tradução*: sentido
  alterado, nome trocado, registro errado.
- **Painel de prévia** — pega erros de *estrutura*.

São problemas distintos e cada um tem seu lugar de aparecer.

O botão Tradução/Original fecha o ciclo: dá para exportar os dois EPUBs e
comparar lado a lado no mesmo leitor.

### Uso menos óbvio: calibragem

Como os limiares da seção 2 são palpites, o preview é como se descobre que um
livro específico precisa de outros números. Converteu, olhou, nenhum título foi
detectado? Aquele livro provavelmente usa títulos só 20% maiores que o corpo.

Hoje isso exige editar o código. Expor esses valores na interface é melhoria
pendente.

### O que o preview não resolve

Ele **mostra** o erro, mas não **acha** o erro. Num livro de 3.000 parágrafos,
revisar tudo visualmente leva horas, e o olho cansa e passa batido.

Isso motiva a próxima seção.

---

## 4. Marcação automática de suspeitos

Antes de recorrer a IA, boa parte do problema se resolve com regras triviais.
A ideia é marcar na margem os blocos provavelmente errados e oferecer um
"ir para o próximo suspeito", para o olho ir direto aos ~40 lugares duvidosos
em vez de varrer 3.000.

Regras que custam zero:

- parágrafo começando com letra minúscula → provável corte indevido;
- título com mais de `MAX_HEADING_WORDS` palavras → provável falso positivo;
- bloco com um ou dois caracteres → provável capitular ou número de página;
- bloco cujo texto se repete quase igual em várias páginas → cabeçalho que
  escapou do filtro;
- parágrafo terminando sem pontuação, antes de quebra de página → candidato a
  junção;
- capítulo com menos de N palavras → provável divisão indevida.

Essa marcação é também **a porta de entrada da IA**: os mesmos blocos marcados
são exatamente os que vale a pena mandar para um modelo decidir.

**Implementado** em `backend/interlinear/core/review.py` (rota
`GET /api/projects/{id}/suspects`). Na etapa de conversão, o bloco suspeito
ganha uma borda pontilhada âmbar e uma linha dizendo o motivo; a lista de
capítulos mostra quantos há em cada um, e "Ir para o próximo" leva de um ao
outro. A lista é recalculada a cada gravação, então corrigir o trecho o tira
dela. Os limites: título com mais de 18 palavras, bloco de até 2 caracteres,
texto de até 12 palavras repetido em 3 páginas ou mais, capítulo com menos de
150 palavras. A regra do hífen ainda não entra: a extração não registra
quando juntou a palavra "na dúvida".

---

## 5. Onde a IA ajuda na conversão

### O ponto central: é classificação, não geração

Para a conversão, a IA não escreve texto. Ela **responde perguntas curtas sobre
fragmentos curtos**. Isso muda tudo em relação a custo e a tamanho de modelo:

- a entrada é um fragmento de duas linhas, não o livro;
- a saída é um rótulo ou um "sim/não", não um parágrafo;
- não é preciso janela de contexto grande;
- um modelo pequeno e barato resolve, e resolve rápido;
- roda bem local — num Mac com Apple Silicon, de graça.

### Tarefas, por ordem de valor

**1. Decidir junção na quebra de página.** O maior ganho. A pergunta é:
*"o fragmento B continua a frase do fragmento A?"*. A heurística só enxerga
pontuação; um modelo entende se a frase está gramaticalmente em aberto.
Entrada: últimos ~120 caracteres de A + primeiros ~120 de B. Saída: sim/não.

**2. Resolver o hífen que as regras não decidem.** O vocabulário do livro e
as regras de `keeps_hyphen` cobrem a maioria; sobra o composto que só aparece
quebrado. Entrada: as duas partes e a frase. Saída: a palavra unida.

**3. Classificar blocos ambíguos.** Para os blocos marcados como suspeitos:
*"isto é título de capítulo, parágrafo, legenda, nota de rodapé ou cabeçalho
que escapou?"*. Vale mandar junto as pistas numéricas que o extrator já tem —
razão de tamanho de fonte, posição na página, contagem de palavras. Modelos
usam bem evidência numérica quando ela vem explícita no prompt.

**4. Achar fronteira de capítulo em livro sem títulos.** Pela leitura do texto:
mudança de cena, salto temporal, encerramento.

### O que a IA não resolve

Vale ser claro, porque nem todo problema é problema de IA:

- **Itálico** — era bug de código, já corrigido: o modelo não pode recuperar
  uma informação que não chegou até ele, então o extrator passou a marcar
  `<em>` e `<strong>` pela fonte de cada caractere.
- **Duas colunas** — é problema de geometria, não de linguagem. Foi resolvido
  com análise de layout (a calha entre as colunas), não com prompt.
- **PDF escaneado** — precisa de OCR, não de modelo de texto. Resolvido com
  Tesseract.

### Arquitetura recomendada: híbrido

As heurísticas resolvem ~97% e são instantâneas e gratuitas. A IA arbitra os 3%
que as heurísticas marcaram como duvidosos. Isso é mais barato *e* melhor que
qualquer um dos dois sozinho — e usa exatamente a mesma lógica de marcação da
seção 4.

```
extração heurística
   ↓
marcação de suspeitos  ──→  ~3% dos blocos
   ↓                              ↓
97% resolvido              modelo decide
   ↓                              ↓
            preview  ←────────────┘
               ↓
         revisão humana
```

### Como ficou no Interlinear

**Implementado** como "Revisar com IA", na etapa de conversão. Usa o provedor
configurado, inclusive o Claude pela assinatura e os modelos locais.

1. Os trechos marcados pela seção 4 vão ao modelo em lotes, cada um com o
   motivo da marcação, a evidência (por exemplo, "repetido nas páginas 3, 5 e
   7"), o tipo do bloco, a página, os vizinhos e o título do livro.
2. O modelo responde com **uma operação de uma lista fechada**: está certo,
   juntar com o anterior ou com o próximo, trocar o tipo, apagar, corrigir o
   texto, começar capítulo ou juntar ao capítulo anterior. Ele não reescreve
   o livro.
3. Cada resposta é **conferida contra o livro**. Só se junta o que parece
   partido; a correção de texto só passa se mudar pouco (até 5% dos
   caracteres) e sem mexer em itálico, negrito ou notas; só se apaga bloco
   curto. O que não passa é descartado.
4. O resultado são **sugestões**, que aparecem no bloco com a confiança do
   modelo e o motivo, e num painel agrupado por operação. Nada muda no livro
   sem você aceitar, uma a uma ou em grupo acima de um limite de confiança.
5. Aceitar é uma edição comum, a mesma do botão correspondente, e é conferida
   de novo, porque você pode ter editado o livro depois da revisão. Uma
   sugestão rejeitada não volta numa revisão nova. Confirmar "está certo"
   tira a marca de trecho duvidoso do bloco.

**Modo automático.** Nas Configurações, em "Revisão da conversão por IA", dá
para trocar "Só sugerir" por "Aplicar sozinho as de baixo risco". Aí, no fim
de cada revisão, as sugestões acima de um limite de confiança (90% por
padrão) são aplicadas sem esperar o clique, mas só as que não mexem na
estrutura do livro e que a conferência consegue checar: apagar número de
página e cabeçalho, juntar parágrafo partido, corrigir letra trocada e
confirmar que um trecho está certo. Trocar o tipo de um bloco, começar ou
juntar capítulo e inserir texto continuam esperando você, porque foi aí que o
modelo errou com confiança alta nos testes. **Tudo o que foi aplicado pode ser
desfeito**, no próprio bloco ("IA aplicou · Desfazer") ou no painel ("Desfazer
as automáticas"); desfeita, a mudança volta a ser sugestão. Uma mudança que
você editou depois não é desfeita por cima da sua edição. Também dá para
pedir que a revisão comece sozinha assim que a importação de um PDF termina.

**Revisão visual.** No mesmo menu, "Páginas com trechos duvidosos" e "Página
N" mandam ao modelo a **imagem da página do PDF** junto com o texto que a
conversão tirou dela. É o único jeito de pegar o que a revisão de texto não vê:
uma linha ou um parágrafo que sumiu na extração (o modelo transcreve e sugere
inserir no lugar certo), letra trocada pelo OCR ("rn" no lugar de "m") e título
que saiu como parágrafo. Precisa do PDF original (livros importados de EPUB
não têm) e de um **modelo que leia imagens**: os Claude, os GPT-4o e mais
novos, os Gemini; nos modelos locais, só os de visão (por exemplo, `llava` ou
`qwen2.5vl` no Ollama). Cada página é uma imagem de dezenas de KB, então custa
mais que a revisão de texto: por isso ela olha as páginas com mais trechos
duvidosos (até 10), ou só a que você escolher. O texto sugerido para inserir
só aparece se ainda não estiver nos blocos em volta, e você o vê inteiro
antes de aceitar.

Num livro de teste com um erro de cada tipo, Claude Haiku e Sonnet acertaram
todas as sugestões em 6 rodadas seguidas, em 3 a 8 segundos por livro. Num
livro real os erros se misturam, então vale conferir antes de aceitar em
grupo.

Na revisão visual, um PDF de teste com três erros plantados (um diálogo
apagado, "rnecanismo" no lugar de "mecanismo" e um título virado parágrafo)
teve os três achados pelo Claude Sonnet, com o diálogo transcrito igual ao
original, e nenhum alarme na página que não tinha erro. Três páginas levaram
12 segundos.

---

## 6. Custos

Contas para um romance de **100.000 palavras** (~350 páginas, ~3.000 blocos,
~580.000 caracteres).

Preços consultados em outubro de 2026. **Confirme antes de se comprometer** —
tabelas de preço mudam com frequência.

### Conversão assistida por IA

O volume é pequeno porque só fragmentos curtos são enviados.

**Só os suspeitos** (~100 blocos, 25 por requisição, 4 requisições):
≈ 7.600 tokens de entrada, 800 de saída.

**Todos os blocos** (3.000 blocos, 120 requisições):
≈ 230.000 de entrada, 24.000 de saída.

| Estratégia | Entrada | Saída | Custo (Flash-Lite / Haiku) |
| ---------- | ------- | ----- | -------------------------- |
| Só suspeitos | 7,6 K | 0,8 K | **~US$ 0,001** |
| Junções de página (~200 decisões) | 15 K | 0,5 K | **~US$ 0,002** |
| Todos os blocos | 230 K | 24 K | **~US$ 0,03** |

**Conclusão: a conversão assistida por IA é gratuita na prática.** Mesmo
classificando o livro inteiro, bloco por bloco, o custo fica em torno de três
centavos de dólar. Não há razão econômica para economizar aqui.

### Tradução — onde o custo realmente está

Com os parâmetros do Interlinear (`batch_chars = 3500`), um livro de 100.000 palavras
dá ~170 lotes:

```
entrada por lote   ≈ 1.430 tokens   (instruções + glossário + contexto + texto)
saída por lote     ≈ 1.200 tokens   (português ocupa ~20% mais que inglês)

total entrada      ≈ 243.000 tokens  (0,25 M)
total saída        ≈ 204.000 tokens  (0,20 M)
```

| Modelo | Entrada / Saída (US$/M) | Custo do livro |
| ------ | ----------------------- | -------------- |
| Gemini Flash-Lite 2.5 | 0,10 / 0,40 | **~US$ 0,11** |
| Claude Haiku 5.5 | 0,10 / 0,50 | **~US$ 0,13** |
| Gemini Flash 2.5 | 0,30 / 2,50 | **~US$ 0,58** |
| Claude Sonnet 5.5 | 2,00 / 10,00 | **~US$ 2,50** |
| Claude Opus 5.5 | 4,00 / 20,00 | **~US$ 5,00** |
| Modelo local (LM Studio / Ollama) | — | **US$ 0** (só tempo) |
| Gemini via AI Studio, camada gratuita | — | **US$ 0** (ver ressalva) |

### Ressalvas

**Camada gratuita do Google AI Studio.** Existe e cobre os modelos Flash, mas
o Google usa o conteúdo enviado para melhorar seus produtos. Para um livro sob
direitos autorais que não é seu, pondere. Os limites de requisição por minuto
também são bem menores que os da camada paga, o que em `concurrency = 3` pode
gerar erro 429 — o tradutor tem retentativa com espera exponencial, mas a
tradução fica lenta.

**Retentativas custam.** Quando um lote volta fora do formato, o tradutor cai
para tradução individual (`_translate_individually`), que gasta mais por bloco
porque repete o prompt de sistema a cada parágrafo. Modelos muito pequenos
erram o formato com mais frequência, o que corrói parte da economia.

**É custo único por livro**, não assinatura.

**Como refazer a conta para o seu livro:** multiplique os totais pela razão
entre o seu número de palavras e 100.000. Um livro de 50.000 palavras custa
metade. A tela de progresso do Interlinear mostra tokens de entrada e saída
consumidos em tempo real, então dá para traduzir um capítulo, ver o gasto real
e extrapolar antes de soltar o livro inteiro.

### Estratégia recomendada

Traduza **um capítulo** em dois ou três modelos, compare a qualidade no painel
e veja o custo real medido. A diferença entre Haiku e Opus é de ~40× no preço;
se a qualidade do barato for suficiente para o seu livro, a escolha é óbvia.
Se não for, você ainda está falando de US$ 5 por um romance inteiro.

---

## 7. Se a origem for EPUB, nada disto se aplica

Vale registrar porque muda completamente o quadro: **traduzir um EPUB pronto
não passa por nenhum dos problemas das seções 1 a 5.**

`core/epub_read.py` lê a estrutura diretamente do arquivo — os capítulos já
estão separados, os parágrafos já estão marcados com `<p>`, os títulos com
`<h1>`. Não há inferência, não há palpite, não há limiar para calibrar. O
itálico inclusive é preservado nesse caminho, porque `_text_of` mantém as tags
inline.

Nesse caso o único custo é a tradução, e a única revisão necessária é de
sentido, não de forma.
