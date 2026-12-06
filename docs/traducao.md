# O livro traduzido: só a tradução, ou bilíngue

O Interlinear guarda o original de cada parágrafo ao lado da tradução (veja o
[guia](guia.md#outras-escolhas)). Por isso o mesmo livro pode sair de três
jeitos, escolhidos na hora de exportar. Este documento explica cada um e como
a tradução frase a frase é feita.

## 1. Os formatos

| Formato | Como sai |
| ------- | -------- |
| Só a tradução | O livro todo traduzido, sem o original. É o padrão |
| Original e tradução, parágrafo a parágrafo | Cada parágrafo do original, menor e em itálico, logo acima da tradução dele |
| Original e tradução, frase a frase | Cada frase do original seguida da tradução dela |

O formato do livro fica em **Tradução deste livro** (o **Trocar**, na nota do
capítulo), junto com os idiomas e o provedor. Ele é o formato da prévia e o
primeiro do menu **Exportar**, mas os outros continuam no menu: dá para baixar
o mesmo livro só traduzido e bilíngue sem trocar nada.

A prévia tem três botões: **Tradução**, **Bilíngue** (o bilíngue do livro,
parágrafo ou frase a frase) e **Original**.

### Para quem é o bilíngue

Para quem está aprendendo o idioma do original, ou quer ler o livro traduzido
sem perder o texto do autor. O original vem antes, para a leitura começar
nele; a tradução vem em seguida, em tamanho normal, para socorrer quando
precisar.

## 2. Parágrafo a parágrafo

Não pede tradução nova: usa a tradução que o livro já tem. Detalhes:

- o original é marcado com o idioma dele (`lang`), para o leitor de EPUB
  hifenizar e pronunciar cada um certo, e o livro declara os dois idiomas;
- em títulos e itens de lista, o original vai dentro do próprio título ou
  item; tabelas saem inteiras, a original antes da traduzida;
- o bloco que não foi traduzido sai uma vez só, no original;
- as chamadas de nota de rodapé levam à nota a partir da tradução;
- separadores de cena e linhas em branco saem uma vez só.

## 3. Frase a frase

### Por que precisa de outra tradução

Para pôr cada frase do original ao lado da tradução dela, a tradução tem de
vir dividida nas mesmas frases. Uma tradução feita parágrafo a parágrafo não
tem essa divisão, e cortá-la depois é adivinhação: idiomas juntam e separam
frases de jeitos diferentes.

Então a tradução frase a frase é pedida assim desde o início. O Interlinear
divide o parágrafo em frases, marca cada uma e pede ao modelo uma tradução
para cada marcador. A instrução pede uma tradução natural, não ao pé da
letra, mas o mais fiel possível, para cada frase traduzida corresponder à do
original.

### Quem divide as frases

O Interlinear, e não o modelo. Assim um erro de divisão nunca desalinha nada:
no pior caso, um par fica com duas frases ou com meia frase. As regras
(`backend/interlinear/core/sentences.py`):

- corta depois de `.` `!` `?` `…`, inclusive com aspas ou parênteses que
  fecham logo depois, quando vem espaço e algo que abre frase (maiúscula,
  número, aspas, travessão);
- não corta em abreviações conhecidas (Sr., Dr., Mr., etc.) de português,
  inglês, espanhol, francês, alemão e italiano, em iniciais (J. R. R.
  Tolkien) nem em reticências seguidas de minúscula;
- diálogo com travessão seguido de minúscula ("— Vamos? — perguntou ela.") é
  uma frase só;
- japonês e chinês cortam em `。！？`, sem precisar de espaço;
- uma "frase" de uma palavra se junta à vizinha;
- itálico e negrito que atravessam o corte são fechados numa frase e reabertos
  na seguinte.

### Quando o modelo não acompanha

Se a resposta de um lote vem com frases a mais ou a menos, os parágrafos dele
são pedidos de novo, um por vez. Se nem assim alinhar, o parágrafo fica com a
tradução inteira, sem divisão, e sai como no parágrafo a parágrafo. Nada se
perde: o pior caso é aquele parágrafo não ficar frase a frase.

### Livro que já tinha tradução

Escolhendo frase a frase num livro já traduzido, a tela mostra quantos
parágrafos estão alinhados. Os que não estão saem parágrafo a parágrafo até
serem traduzidos de novo, e o botão **Traduzir alinhado** faz isso.

Traduções que você escreveu à mão ficam de fora, a não ser que marque a opção
para incluí-las. Nesse caso, a tradução nova substitui o que você escreveu.

### Editando

- Editar a tradução de um parágrafo alinhado desfaz o alinhamento dele: o
  texto que você escreveu vale, e o parágrafo passa a sair parágrafo a
  parágrafo.
- Juntar dois parágrafos alinhados soma as frases dos dois.

## 4. Limitações

- **O EPUB frase a frase ainda sai como parágrafo a parágrafo.** A tradução e
  o alinhamento já são frase a frase, mas o XHTML que intercala
  as frases ainda não foi feito. O que já foi traduzido alinhado fica
  guardado e passa a sair frase a frase quando essa parte entrar, sem traduzir
  de novo.
- A divisão de frases usa regras, não um modelo de linguagem. Abreviações
  fora da lista e pontuação incomum podem cortar no lugar errado; o efeito é
  um par com duas frases ou meia frase, nunca uma tradução trocada.
- O frase a frase custa um pouco mais de tokens que a tradução comum, por
  causa dos marcadores, e lotes desalinhados são refeitos parágrafo a
  parágrafo.
