# Enviar o livro ao Kindle

## O que faz

**Exportar → Enviar ao Kindle…** manda o EPUB por e-mail para o endereço
`@kindle.com` do seu aparelho. A Amazon não tem API para isso: o e-mail é o
único caminho. Não há servidor do Interlinear no meio: o livro sai da sua
própria conta de e-mail.

Regras da Amazon e do Google conferidas em dezembro de 2026.

## Antes de começar

1. **Ache o endereço do seu Kindle.** Em "Gerenciar seu conteúdo e
   dispositivos" (`amazon.com.br/mycd` para conta brasileira, `amazon.com/mycd`
   para conta americana), abra Preferências → Configurações de documentos
   pessoais. O endereço termina em `@kindle.com`.
2. **Aprove o remetente.** Na mesma página, em "Lista de e-mails aprovados
   para documentos pessoais", adicione o e-mail de onde o livro vai sair. O
   Interlinear mostra o endereço certo no passo 3 das Configurações. Não
   conte que o e-mail da conta Amazon já está na lista: confira.

## Cadastrar os Kindles

Configurações → Enviar para o Kindle → Seus Kindles. Dê um nome e cole o
endereço. Só endereços `@kindle.com` valem, e cabem até 15.

![Configurações do envio ao Kindle, com um Kindle cadastrado e o SMTP do iCloud](kindle-configuracoes.png)

## Forma de envio

### Entrar com Google (Gmail)

Só existe no aplicativo instalado (macOS e Windows) e no comando
`interlinear`. No Docker não existe: lá, use o SMTP.

- O Google mostra um aviso de "app não verificado". Clique em "Avançado" e
  siga. Na tela de permissões, deixe marcada a caixa **Enviar e-mail em seu
  nome**; sem ela o app não consegue enviar.
- O app só pede para enviar e-mail. Não lê as suas mensagens.
- O token de acesso fica no chaveiro do sistema, não em arquivo.
- **Desconectar** apaga o token e avisa o Google. Para revogar por conta
  própria, use `myaccount.google.com/connections`. Revogado, o app pede para
  você entrar de novo.

### SMTP (outro e-mail)

| Provedor | Servidor | Porta | Segurança | Senha |
| -------- | -------- | ----- | --------- | ----- |
| Gmail | `smtp.gmail.com` | 465 | SSL | Senha de app (exige verificação em 2 etapas) |
| iCloud | `smtp.mail.me.com` | 587 | STARTTLS | Senha específica de app; o usuário é o endereço completo |
| Yahoo | `smtp.mail.yahoo.com` | 465 | SSL | Senha de app ("Gerar senha de app") |

Outlook.com e Hotmail não funcionam: a Microsoft só aceita login moderno no
SMTP, e o app avisa quando você digita um desses servidores.

- **Testar conexão** só conecta e autentica. Não manda e-mail e não conta
  para os limites da Amazon.
- A senha vai para o chaveiro do sistema.
- No Docker não há chaveiro: ponha `INTERLINEAR_SMTP_PASSWORD` no `.env`. Fica
  em texto puro no disco, como as chaves de IA
  ([configuração](configuracao.md)).

## Enviar

Abra o livro, **Exportar → Enviar ao Kindle…**, escolha o formato e o Kindle e
clique em **Enviar**.

| Formato | O que vai |
| ------- | --------- |
| Original | O livro como foi importado |
| Traduzido | Só a tradução |
| Bilíngue, parágrafo a parágrafo | Original e tradução, um parágrafo de cada |
| Bilíngue, frase a frase | Só aparece quando o livro está nesse formato; por enquanto sai como o bilíngue, parágrafo a parágrafo |

O formato do livro já vem marcado. Os que dependem de tradução ficam
desabilitados enquanto nada foi traduzido.

Antes de mandar, o app confere o EPUB (estrutura, manifesto, XHTML, metadados,
imagens e tamanho). Um problema grave **bloqueia** o envio e é listado na
folha; um problema menor só **avisa**, e o livro sai.

Limites de tamanho:

- **25 MB** pelo Google e pelo SMTP do Gmail;
- **50 MB** em qualquer caso (limite da Amazon por e-mail).

Passou do limite? Reduza as imagens do livro e tente de novo.

![Folha "Enviar ao Kindle", com os três formatos, o Kindle e o remetente](kindle-enviar.png)

## Depois do envio

O envio é uma integração sem retorno: o app sabe que o servidor de e-mail
**aceitou** a mensagem, não que o livro **chegou**. Se a Amazon recusar o
arquivo, ela avisa por e-mail. Costuma levar alguns minutos para o livro
aparecer.

Os códigos da Amazon que importam:

| Código | O que significa | O que fazer |
| ------ | --------------- | ----------- |
| E001 | Formato não suportado, arquivo corrompido ou inválido | Gere o EPUB de novo e confira os avisos da folha |
| E007 | Anexo acima de 50 MB | Reduza as imagens |
| E009 | Nenhum anexo | Tente de novo |
| E010 a E012 | Envios demais: aviso, análise e suspensão do Send to Kindle | Pare de enviar; veja o limite abaixo |
| E013, E016 | Entregue, mas sem refluxo de texto nem ajuste de letra | Confira o livro no aparelho |
| E014 | Remetente fora da lista de aprovados | Aprove o remetente na Amazon |
| E999 | Erro interno da Amazon | Tente de novo em 15 a 30 minutos |

O app **nunca reenvia sozinho**: envios repetidos podem suspender o Send to
Kindle. Fique abaixo de uns 10 por dia.

O painel **Envios ao Kindle** (atrás da Prévia, ou no menu Janela) lista os
envios que o servidor aceitou, o mais recente em cima.

![Painel Envios ao Kindle, com dois envios](kindle-envios.png)

## Problemas comuns

| O que aparece | O que fazer |
| ------------- | ----------- |
| O app disse que enviou, mas nada chegou | Espere alguns minutos e olhe o seu e-mail: a Amazon avisa quando recusa. Confira o remetente na lista de aprovados e o endereço do Kindle |
| "Entrar com Google" está desabilitado, com "O login com Google só existe no aplicativo instalado (Mac ou Windows). No Docker, o envio ao Kindle é pelo SMTP." | Você está no Docker. Use o SMTP |
| ... com "O login com Google precisa do chaveiro do sistema, que não existe aqui. Use o envio pelo SMTP." | O sistema não tem chaveiro (Linux sem Secret Service). Use o SMTP |
| ... com "Esta versão do Interlinear ainda não tem o login com Google configurado (falta o cliente OAuth do Google). Use o envio pelo SMTP." | Esta versão ainda não traz o login com Google. Use o SMTP |
| "O Google não deu a permissão de enviar e-mail: na tela do Google, marque a caixa 'Enviar e-mail em seu nome' e entre de novo." | Entre de novo e deixe a caixa marcada |
| "Entre de novo com o Google nas preferências do envio ao Kindle." | A permissão foi revogada ou venceu. Entre de novo |
| "... recusou o usuário ou a senha. A maioria dos provedores exige uma senha de app, e não a senha normal da conta." | Gere uma senha de app no provedor e cole no lugar da senha normal |
| "A Microsoft não aceita mais senha no SMTP do Outlook.com e do Hotmail..." | Use outro e-mail (Gmail, iCloud ou Yahoo) |
| "O EPUB tem problemas que fariam a Amazon recusá-lo. Nada foi enviado." | Leia a lista abaixo da mensagem. Se for o tamanho, reduza as imagens (25 MB pelo Gmail, 50 MB no geral) |
| "Não há chaveiro do sistema disponível para guardar a senha..." | No Docker e em Linux sem chaveiro, defina `INTERLINEAR_SMTP_PASSWORD` e reinicie |

## Por dentro

### O login com Google

```
Interlinear                         Navegador                       Google
    │ 1. gera code_verifier (aleatório), code_challenge (SHA-256 dele) e state
    │ 2. abre ───────────────────────► accounts.google.com/o/oauth2/v2/auth?
    │                                   client_id, response_type=code,
    │                                   scope="openid email https://www.googleapis.com/auth/gmail.send",
    │                                   redirect_uri=http://127.0.0.1:<porta>/oauth/google/callback,
    │                                   code_challenge, code_challenge_method=S256, state
    │                                   a pessoa entra e autoriza
    │ 3. ◄──────────────── redireciona para 127.0.0.1:<porta>/oauth/google/callback?code=…&state=…
    │ 4. confere o state; troca code + code_verifier por tokens ───────────────────►
    │ ◄──────────────────────────────── access_token (≈1 h), refresh_token, id_token
    │ 5. lê o e-mail do id_token; guarda o refresh_token no chaveiro
```

### Três decisões

- **PKCE, e não o client secret.** O app é distribuído (instalador, PyPI), então
  qualquer segredo embutido é público. O Google trata o secret de "app para
  computador" como não confidencial; o PKCE é o que garante que quem troca o
  código é quem começou o login.
- **Integração sem retorno.** A Amazon não tem API de envio nem avisa o
  remetente. O app só afirma o que sabe (o servidor aceitou), nunca reenvia
  sozinho e o histórico só guarda envios aceitos.
- **Sem serviço de e-mail transacional.** Um serviço no meio exigiria um
  servidor nosso, com o seu livro passando por ele. Do jeito atual, o livro
  sai da sua conta e nada fica com a gente.
