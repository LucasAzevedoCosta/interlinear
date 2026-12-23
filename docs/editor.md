# A bancada: painéis, texto e tipografia

A bancada é a tela onde o livro é editado, tanto na etapa de conversão quanto
na de tradução. Este documento explica como ela se organiza e como dar ao
livro a aparência que você quer. A revisão por IA da conversão está em
[conversao.md](conversao.md), seções 4 e 5. Os formatos bilíngues estão em
[traducao.md](traducao.md).

## 1. Painéis e áreas de trabalho

A bancada é feita de painéis:

| Painel | O que mostra |
| ------ | ------------ |
| Capítulos | A lista de capítulos e quantos trechos duvidosos cada um tem |
| Texto | O editor, bloco a bloco |
| Prévia | O capítulo como vai sair no EPUB, gerado pelo mesmo código da exportação |
| Original · PDF | A página do PDF de onde o texto veio (só em livros importados de PDF) |
| Envios ao Kindle | Os envios deste livro ao Kindle que o servidor de e-mail aceitou, do mais recente ao mais antigo. Nas áreas prontas começa como aba atrás da Prévia |
| Propriedades, Parágrafo, Caractere, Estilos de parágrafo | A tipografia do bloco selecionado (seção 4) |

Cada painel pode ser arrastado pela aba para qualquer lado, agrupado em abas
com outros ou solto como janela flutuante. O menu **Janela** abre e fecha os
painéis, solta o painel ativo e gerencia as áreas de trabalho.

Uma **área de trabalho** é uma disposição dos painéis com nome. Há quatro
prontas:

- **Padrão**: capítulos, texto e prévia lado a lado;
- **Foco no texto**: capítulos e texto, com a prévia numa aba atrás do texto;
- **Prévia lado a lado**: texto e prévia com a mesma largura;
- **Tipografia**: a Padrão com uma coluna à direita para os painéis de tipografia.

O que você mexe fica guardado na área atual até **Redefinir**, que a devolve
ao desenho original. Para guardar uma disposição sua, crie uma **nova área**.
As áreas ficam gravadas no servidor (no volume de dados), e não no navegador,
então sobrevivem a limpar o navegador ou trocar de navegador.

## 2. O painel do PDF original

Começa como aba atrás do Texto. Aberto, mostra a página do PDF de onde veio o
bloco selecionado e destaca o retângulo em que ele estava. O painel segue a
seleção e a rolagem do texto. Passando o mouse pela página, as caixas dos
outros blocos aparecem; clicar numa delas leva ao bloco no texto.

Serve para conferir a conversão, e também a tradução, contra o livro de
verdade sem sair da bancada. Só funciona em livros importados de PDF: um EPUB
não tem páginas (veja o [guia](guia.md), seção 1).

As páginas são geradas sob demanda, só quando o painel está visível, e ficam
guardadas no projeto depois da primeira vez.

## 3. Editando o texto

### Texto formatado

Original e tradução aparecem já formatados: itálico, negrito, sobrescrito e
subscrito, sem as tags à vista. O que se pode guardar é o mesmo que o EPUB
aceita, nada além:

- **Cmd/Ctrl+B** e **Cmd/Ctrl+I**: negrito e itálico no trecho selecionado;
- **Enter** não cria parágrafo, porque cada parágrafo é um bloco. Para criar
  outro, use o **+** entre os blocos (seção 5);
- **Shift+Enter**: quebra de linha dentro do parágrafo;
- colar e arrastar texto entram sempre como texto puro, para não trazer
  formatação de outro programa;
- tabelas continuam num campo de texto simples, com as colunas separadas por
  ` | `.

### Barra de ferramentas

Uma barra vertical ao lado do texto, no estilo dos programas da Adobe:

| Ferramenta | Tecla | O que faz |
| ---------- | ----- | --------- |
| Selecionar | V | Clicar escolhe o bloco sem pôr o cursor no texto, para mexer na formatação sem alterar o texto sem querer |
| Texto | T | O padrão: clicar põe o cursor no texto |
| Espaçamento | E | Mostra o espaço entre todos os blocos, com o valor |
| Conta-gotas | I | Copia o estilo e o ajuste do bloco selecionado para cada bloco clicado depois (Esc sai) |
| Separador de cena | S | Insere `* * *` depois do bloco selecionado |

A barra também tem o zoom do texto, desfazer e refazer, e o botão de recolher
os painéis para ficar só com o texto (**Tab**). As letras funcionam fora de
um campo de texto.

### Desfazer

São dois desfazeres, de propósito:

- **dentro de um campo**, Cmd/Ctrl+Z é o do próprio navegador, que conhece
  cada letra digitada;
- **fora de um campo**, Cmd/Ctrl+Z e Cmd/Ctrl+Shift+Z (ou Ctrl+Y) desfazem e
  refazem a formatação: ajuste de bloco, espaço entre blocos, estilo
  escolhido, mudança num estilo do livro e conta-gotas.

Inserir, apagar e juntar blocos têm o **Desfazer** do aviso que aparece na
hora.

## 4. Estilos de parágrafo

A tipografia segue a ideia do InDesign: cada bloco usa um **estilo**, e pode
ter um **ajuste** só dele por cima.

Os estilos prontos são Parágrafo, Primeiro parágrafo, Título 1 a 3, Citação e
Item de lista. Cada tipo de bloco usa o seu automaticamente. O primeiro
parágrafo depois de um título, por exemplo, sai sem recuo. Você pode:

- mudar um estilo pronto, e a mudança vale para o livro inteiro;
- criar um estilo seu a partir de um pronto;
- trocar o estilo de um bloco (ou voltar ao **Automático**);
- ajustar só um bloco, sem mexer no estilo.

Os painéis:

| Painel | Para quê |
| ------ | -------- |
| Propriedades | Tipo e página do bloco, o estilo dele, os ajustes que tem e **Limpar ajuste** |
| Parágrafo | Alinhamento, recuo da 1ª linha, margens, espaço antes e depois, entrelinha, página nova |
| Caractere | Fonte, tamanho, negrito, itálico, versalete; no trecho selecionado, negrito, itálico, sobrescrito e subscrito |
| Estilos de parágrafo | Aplicar, editar, criar, renomear, apagar e voltar ao padrão |

Nos painéis Parágrafo e Caractere, o que foi ajustado no bloco fica marcado e
pode voltar ao valor do estilo.

**Ctrl+Alt+1 a 9** aplicam o estilo 1 a 9 da lista ao bloco selecionado,
mesmo com o cursor no texto; **Ctrl+Alt+0** volta ao automático.

### Por que estas propriedades, e não outras

O livro vai ser lido num leitor de EPUB, que deixa a pessoa trocar fonte,
tamanho e modo noturno. As escolhas seguem isso:

- **medidas em `em`**, relativas ao tamanho de letra que o leitor escolher, e
  entrelinha sem unidade. Medidas absolutas brigariam com o tamanho escolhido
  pela pessoa;
- **sem cor**: o modo noturno inverte o fundo, e um texto com cor fixa some ou
  fica ilegível;
- **lista fechada**: cada propriedade tem tipo e faixa, conferidos no
  servidor. Nada do que a interface manda vai para o CSS sem passar por essa
  conferência, para o EPUB continuar válido.

Um livro em que nenhum estilo foi mexido sai idêntico ao de antes dos
estilos.

## 5. Espaço entre blocos e elementos de página

Entre cada dois blocos do texto há uma faixa com duas coisas:

- **uma alça** para arrastar o espaço entre os blocos. O valor anda de 0,5 em
  0,5 em (com Alt, de 0,1 em 0,1) e aparece enquanto você arrasta. Duplo
  clique ou Delete voltam ao espaço do estilo, e as setas ajustam pelo
  teclado. O espaço vira um ajuste de bloco, o mesmo que o painel Parágrafo
  edita;
- **um +** para inserir ali um elemento:

| Elemento | Atalho num campo de texto |
| -------- | ------------------------- |
| Linha em branco | Cmd/Ctrl+Shift+Enter |
| Separador de cena (`* * *`, com o sinal editável) | Cmd/Ctrl+Shift+8 |
| Quebra de página | Cmd/Ctrl+Enter |
| Parágrafo novo (só na conversão) | |

Os atalhos inserem depois do bloco em que está o cursor. Separadores, linhas
em branco e quebras de página ficam fora da tradução e das contagens, e o
parágrafo que vem depois deles começa sem recuo.

Um detalhe do CSS explica o comportamento da alça: a margem de baixo de um
bloco e a de cima do seguinte não se somam, vale a maior. Por isso arrastar
define o espaço entre os dois: grava o espaço depois do bloco de cima e, se o
espaço antes do bloco de baixo for maior, baixa esse também.

## 6. Atalhos

| Atalho | Onde | O que faz |
| ------ | ---- | --------- |
| V, T, E, I | Fora de um campo | Ferramentas Selecionar, Texto, Espaçamento, Conta-gotas |
| S | Fora de um campo | Separador de cena depois do bloco selecionado |
| Tab | Fora de um campo | Recolher os painéis |
| Cmd/Ctrl+Z, Cmd/Ctrl+Shift+Z | Fora de um campo | Desfazer e refazer a formatação |
| Cmd/Ctrl+B, Cmd/Ctrl+I | No texto | Negrito e itálico |
| Shift+Enter | No texto | Quebra de linha |
| Cmd/Ctrl+Enter | No texto | Quebra de página depois do bloco |
| Cmd/Ctrl+Shift+Enter | No texto | Linha em branco depois do bloco |
| Cmd/Ctrl+Shift+8 | No texto | Separador de cena depois do bloco |
| Ctrl+Alt+1…9, Ctrl+Alt+0 | Em qualquer lugar | Estilo 1…9 da lista, ou automático |
