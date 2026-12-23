/* Interlinear — envio do livro ao Kindle.

   Três lugares na tela, todos aqui:
     - o bloco "Enviar para o Kindle" da página de Configurações (Kindles,
       Google ou SMTP, o passo a passo da aprovação do remetente na Amazon);
     - a folha "Enviar ao Kindle", aberta pelo menu Exportar ou pelo painel;
     - o painel "Envios ao Kindle" da bancada, com o histórico do livro.

   Do app.js vêm `state`, `api`, `toast`, `flushSaves`, `bookLayout` e `$`. Este
   arquivo carrega depois do app.js, que já rodou a rota inicial: por isso o
   módulo se inicializa sozinho no fim, e o app.js só o chama em cliques e na
   abertura de um livro (ou por kindleHook).

   Tudo o que vem do servidor ou do usuário entra na tela por textContent,
   nunca por innerHTML.
*/

'use strict';

const Kindle = (() => {
  const SETTINGS_ROUTE = '#/configuracoes';
  // O `state` do login com Google vale 10 minutos no backend.
  const GOOGLE_WAIT_MS = 10 * 60 * 1000;

  // As preferências ({destinations, method, smtp, password, presets, ...}) e o
  // estado da conta Google. Nulos até carregar (ou se a carga falhar).
  let settings = null;
  let google = null;

  // Esperando o login no navegador: {url, since}.
  let waitingGoogle = null;
  let googleTimer = null;

  // O envio em andamento ({id, projectId}) e a última foto dele.
  let job = null;
  let jobView = null;
  let jobTimer = null;

  // O histórico do livro aberto, do mais recente ao mais antigo.
  let history = [];
  let historyError = '';

  const LAYOUT_NAMES = {
    original: 'Original',
    translated: 'Traduzido',
    paragraph: 'Bilíngue',
    sentence: 'Bilíngue (frase a frase)',
  };
  const STAGE_TEXT = {
    preparing: 'Gerando o EPUB…',
    checking: 'Conferindo o EPUB…',
    sending: 'Enviando…',
  };

  /* ------------------------------------------------------------- pequenos */

  function h(tag, props = {}, ...children) {
    const element = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key === 'text') element.textContent = value;
      else if (key === 'class') element.className = value;
      else if (key === 'dataset') Object.assign(element.dataset, value);
      else if (key === 'on') for (const [name, fn] of Object.entries(value)) element[name] = fn;
      else element.setAttribute(key, value);
    }
    element.append(...children);
    return element;
  }

  const settingsOpen = () => location.hash === SETTINGS_ROUTE;

  const post = (path, body) =>
    api(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });

  function layoutLabel(layout) {
    return LAYOUT_NAMES[layout] || layout;
  }

  // "11/12 20:10", com o ano só quando não é o atual. Montado à mão: o
  // toLocaleString põe vírgula no meio.
  function formatWhen(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return '';
    const two = (n) => String(n).padStart(2, '0');
    const day = `${two(date.getDate())}/${two(date.getMonth() + 1)}`;
    const year = date.getFullYear() === new Date().getFullYear() ? '' : `/${date.getFullYear()}`;
    return `${day}${year} ${two(date.getHours())}:${two(date.getMinutes())}`;
  }

  // O mesmo cálculo do backend: megabytes decimais, vírgula.
  function formatSize(bytes) {
    return `${(bytes / 1e6).toFixed(1).replace('.', ',')} MB`;
  }

  /* ---------------------------------------------------------------- estado */

  async function refresh() {
    try {
      const [kindleData, googleData] = await Promise.all([
        api('/api/kindle/settings'),
        api('/api/google/status'),
      ]);
      settings = kindleData.kindle;
      google = googleData;
    } catch (error) {
      settings = null;
      google = null;
      // Fora das Configurações a falha é silenciosa: o item do menu só fica
      // desabilitado.
      if (settingsOpen()) toast(error.message, 'error');
    }
    if (settingsOpen()) renderSettings();
    renderPanel();
  }

  // Se dá para enviar agora, e de que endereço sairia o e-mail.
  function ready() {
    if (!settings || !google) return { ok: false, from: '', method: settings?.method || '' };
    const method = settings.method;
    const smtp = settings.smtp;
    const from = method === 'google' ? google.email || '' : smtp.username || '';
    const canSend =
      method === 'google'
        ? Boolean(google.available && google.connected)
        : Boolean(smtp.host && smtp.username && settings.password.source !== '');
    return { ok: settings.destinations.length > 0 && canSend, from, method };
  }

  // Grava as preferências. O backend recebe o objeto inteiro; o que não
  // muda sai do que está gravado. Levanta o erro do backend.
  async function save(partial) {
    const body = {
      destinations: settings.destinations.map(({ id, label, address }) => ({ id, label, address })),
      method: settings.method,
      smtp: settings.smtp,
      ...partial,
    };
    const data = await api('/api/kindle/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    settings = data.kindle;
    renderSettings();
    renderPanel();
  }

  /* ------------------------------------------------- Configurações: Kindles */

  function renderList() {
    const box = $('kindleList');
    box.replaceChildren();
    if (!settings.destinations.length) {
      box.append(h('p', { class: 'field__hint', text: 'Nenhum Kindle cadastrado.' }));
      return;
    }
    for (const destination of settings.destinations) {
      box.append(
        h(
          'div',
          { class: 'kindle-item' },
          h('b', { text: destination.label }),
          h('span', { text: ` · ${destination.address} · ` }),
          h('button', {
            class: 'btn btn--quiet',
            type: 'button',
            text: 'Remover',
            on: { onclick: () => removeKindle(destination.id) },
          })
        )
      );
    }
  }

  async function changeKindles(destinations) {
    try {
      await save({ destinations });
      return true;
    } catch (error) {
      toast(error.message, 'error');
      return false;
    }
  }

  async function addKindle() {
    const label = $('kindleLabel').value.trim();
    const address = $('kindleAddress').value.trim();
    const saved = settings.destinations.map(({ id, label: l, address: a }) => ({ id, label: l, address: a }));
    if (await changeKindles([...saved, { label, address }])) {
      $('kindleLabel').value = '';
      $('kindleAddress').value = '';
    }
  }

  async function removeKindle(id) {
    const left = settings.destinations
      .filter((d) => d.id !== id)
      .map(({ id: i, label, address }) => ({ id: i, label, address }));
    await changeKindles(left);
  }

  /* ------------------------------------------- Configurações: como enviar */

  function renderMethod() {
    const googleRadio = document.querySelector('input[name="kindleMethod"][value="google"]');
    const smtpRadio = document.querySelector('input[name="kindleMethod"][value="smtp"]');
    googleRadio.disabled = !google?.available;
    googleRadio.checked = settings.method === 'google';
    smtpRadio.checked = settings.method === 'smtp';
    // O motivo vem do backend (no Docker, por exemplo, o login não existe).
    $('kindleGoogleReason').textContent = google && !google.available ? google.reason || '' : '';
    $('kindleSmtp').hidden = settings.method !== 'smtp';
    renderGoogle();
  }

  async function changeMethod(method) {
    if (method === settings.method) return;
    try {
      await save({ method });
    } catch (error) {
      toast(error.message, 'error');
      renderMethod();
    }
    // Quem sai do Google não fica esperando o login.
    if (settings.method !== 'google') stopGoogleWait();
  }

  function renderGoogle() {
    const box = $('kindleGoogle');
    box.replaceChildren();
    if (!settings || settings.method !== 'google') {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const status = (...content) =>
      h('p', { class: 'connect__status' }, h('span', { class: 'connect__dot' }), ...content);

    if (google?.connected) {
      box.dataset.state = 'ok';
      box.append(
        status('Conectado como ', h('b', { text: google.email || '' })),
        h('button', {
          class: 'btn btn--quiet connect__login',
          id: 'kindleGoogleLogout',
          type: 'button',
          text: 'Desconectar',
          on: { onclick: googleLogout },
        })
      );
    } else if (waitingGoogle) {
      box.dataset.state = 'busy';
      box.append(
        status('Termine o login no navegador. Esta tela atualiza sozinha.'),
        h(
          'p',
          { class: 'field__hint' },
          h('a', {
            href: waitingGoogle.url,
            target: '_blank',
            rel: 'noopener',
            text: 'Abrir a página do Google de novo',
          })
        )
      );
    } else {
      box.dataset.state = 'todo';
      box.append(
        h('button', {
          class: 'btn',
          id: 'kindleGoogleLogin',
          type: 'button',
          text: 'Entrar com Google',
          on: { onclick: googleLogin },
        }),
        h('p', {
          class: 'field__hint',
          text:
            'Abre o navegador na página do Google. O Interlinear só pede permissão ' +
            'para enviar e-mail, não para ler os seus.',
        })
      );
    }
  }

  async function googleLogin() {
    try {
      const data = await post('/api/google/login');
      waitingGoogle = { url: data.url, since: Date.now() };
      renderGoogle();
      clearInterval(googleTimer);
      googleTimer = setInterval(pollGoogle, 2000);
    } catch (error) {
      toast(error.message, 'error');
    }
  }

  function stopGoogleWait() {
    clearInterval(googleTimer);
    googleTimer = null;
    if (waitingGoogle) {
      waitingGoogle = null;
      if (settings) renderGoogle();
    }
  }

  async function pollGoogle() {
    // Parou de esperar: fechou as Configurações, venceu o prazo do backend.
    if (!settingsOpen() || !waitingGoogle || Date.now() - waitingGoogle.since > GOOGLE_WAIT_MS) {
      stopGoogleWait();
      return;
    }
    try {
      const status = await api('/api/google/status');
      if (!waitingGoogle) return;
      if (status.connected) {
        google = status;
        stopGoogleWait();
        renderMethod();
        renderSteps();
        renderPanel();
      }
    } catch (error) {
      /* tenta de novo no próximo ciclo */
    }
  }

  async function googleLogout() {
    try {
      const result = await post('/api/google/logout');
      if (result.warning) toast(result.warning, 'error');
    } catch (error) {
      toast(error.message, 'error');
    }
    await refresh();
  }

  /* --------------------------------------------------- Configurações: SMTP */

  function fillSmtp() {
    const smtp = settings.smtp;
    const select = $('kindleSmtpPreset');
    if (!select.options.length) {
      for (const [key, preset] of Object.entries(settings.presets)) {
        select.append(h('option', { value: key, text: preset.label }));
      }
    }
    select.value = smtp.preset;
    $('kindleSmtpHost').value = smtp.host;
    $('kindleSmtpPort').value = smtp.port;
    $('kindleSmtpSecurity').value = smtp.security;
    $('kindleSmtpUser').value = smtp.username;
    $('kindleSmtpPassword').value = '';
    renderPasswordHint();
    checkHostWarning();
  }

  function renderPasswordHint() {
    const { source, env, message } = settings.password;
    const field = $('kindleSmtpPassword');
    let hint = '';
    let locked = false;
    if (source === 'keychain') {
      hint = 'Guardada no chaveiro do sistema. Deixe em branco para manter.';
    } else if (source === 'env') {
      hint = `A senha vem da variável ${env}.`;
      locked = true;
    } else if (!settings.keychain_available) {
      hint = message;
      locked = true;
    }
    field.disabled = locked;
    $('kindlePasswordHint').textContent = hint;
    $('kindlePasswordHint').hidden = !hint;
  }

  // O servidor que o backend recusa (Outlook): avisa na hora e trava os botões.
  function checkHostWarning() {
    const host = $('kindleSmtpHost').value.trim().toLowerCase().replace(/\.$/, '');
    const warning = settings?.host_warnings?.[host] || '';
    const box = $('kindleHostWarning');
    box.textContent = warning;
    box.hidden = !warning;
    $('kindleSave').disabled = Boolean(warning);
    $('kindleTest').disabled = Boolean(warning);
  }

  function pickPreset() {
    const preset = settings.presets[$('kindleSmtpPreset').value];
    // "Outro" deixa os campos como estão.
    if (!preset || $('kindleSmtpPreset').value === 'other') return;
    $('kindleSmtpHost').value = preset.host;
    $('kindleSmtpPort').value = preset.port;
    $('kindleSmtpSecurity').value = preset.security;
    checkHostWarning();
  }

  function editedByHand(event) {
    $('kindleSmtpPreset').value = 'other';
    if (event.target.id === 'kindleSmtpSecurity') {
      // 465 e 587 são as portas de cada tipo; outra porta o usuário escolheu.
      const port = Number($('kindleSmtpPort').value);
      if (port === 465 || port === 587) {
        $('kindleSmtpPort').value = $('kindleSmtpSecurity').value === 'ssl' ? 465 : 587;
      }
    }
  }

  // Grava o SMTP e a senha (se digitada). Nunca manda senha vazia: apagar a
  // senha guardada fica fora desta tela.
  async function saveSmtp({ quiet = false } = {}) {
    const partial = {
      method: settings.method,
      smtp: {
        preset: $('kindleSmtpPreset').value,
        host: $('kindleSmtpHost').value.trim(),
        port: Number($('kindleSmtpPort').value),
        security: $('kindleSmtpSecurity').value,
        username: $('kindleSmtpUser').value.trim(),
      },
    };
    const password = $('kindleSmtpPassword').value;
    if (password) partial.password = password;
    try {
      await save(partial);
      if (!quiet) toast('Preferências salvas');
      return true;
    } catch (error) {
      toast(error.message, 'error');
      return false;
    }
  }

  async function testSmtp() {
    const button = $('kindleTest');
    button.disabled = true;
    try {
      // O backend testa o que está gravado: grava o da tela antes.
      if (!(await saveSmtp({ quiet: true }))) return;
      const result = await post('/api/kindle/test');
      toast(result.message);
    } catch (error) {
      toast(error.message, 'error');
    } finally {
      checkHostWarning();
    }
  }

  /* -------------------------------------------- Configurações: aprovação */

  function renderSteps() {
    const list = $('kindleSteps');
    const link = (href, text) => h('a', { href, target: '_blank', rel: 'noopener', text });
    const { from } = ready();
    list.replaceChildren(
      h(
        'li',
        {},
        'Abra “Gerenciar seu conteúdo e dispositivos” na Amazon: ',
        link('https://www.amazon.com.br/mycd', 'amazon.com.br/mycd'),
        ' (conta brasileira) ou ',
        link('https://www.amazon.com/mycd', 'amazon.com/mycd'),
        ' (conta americana).'
      ),
      h(
        'li',
        {},
        'Em ',
        h('b', { text: 'Preferências' }),
        ', abra ',
        h('b', { text: 'Configurações de documentos pessoais' }),
        '.'
      ),
      h(
        'li',
        {},
        'Em ',
        h('b', { text: 'Lista de e-mails aprovados para documentos pessoais' }),
        ', adicione ',
        from ? h('b', { text: from }) : 'o endereço de onde você vai enviar',
        '.'
      )
    );
  }

  function renderSettings() {
    if (!settings) return;
    renderList();
    renderMethod();
    fillSmtp();
    renderSteps();
  }

  /* ----------------------------------------------------------------- folha */

  function projectBusy() {
    return Boolean(job && state.project && job.projectId === state.project.id);
  }

  function sheetIsOpen() {
    return !$('kindleSheet').hidden;
  }

  function setSheetBusy() {
    const busy = projectBusy();
    $('kindleSend').disabled = busy;
    $('kindleDestination').disabled = busy;
    for (const input of $('kindleLayouts').querySelectorAll('input')) {
      input.disabled = busy || input.dataset.locked === 'true';
    }
  }

  function renderLayouts() {
    const translated = state.project?.translated_count || 0;
    const options = [
      ['original', 'Original', false],
      ['translated', 'Traduzido', !translated],
      ['paragraph', 'Bilíngue, parágrafo a parágrafo', !translated],
    ];
    // O formato frase a frase não está no menu Exportar: só aparece quando é o
    // formato do livro.
    if (bookLayout() === 'sentence') {
      options.push(['sentence', 'Bilíngue, frase a frase', !translated]);
    }
    const chosen = options.find(([value, , locked]) => value === bookLayout() && !locked)
      ? bookLayout()
      : 'original';

    const fieldset = $('kindleLayouts');
    fieldset.querySelectorAll('label').forEach((label) => label.remove());
    for (const [value, name, locked] of options) {
      const input = h('input', { type: 'radio', name: 'kindleLayout', value });
      input.checked = value === chosen;
      input.disabled = locked;
      input.dataset.locked = String(locked);
      const text = h('span', {}, h('b', { text: name }));
      if (locked) text.append(h('small', { text: 'Nada traduzido ainda' }));
      fieldset.append(h('label', { class: 'layout-choice__item' }, input, text));
    }
  }

  function renderDestinations() {
    const select = $('kindleDestination');
    select.replaceChildren();
    for (const destination of settings.destinations) {
      select.append(
        h('option', { value: destination.id, text: `${destination.label} · ${destination.address}` })
      );
    }
  }

  function renderFrom() {
    const { from, method } = ready();
    $('kindleFrom').replaceChildren(
      'De: ',
      h('b', { text: from }),
      ` (${method === 'google' ? 'Gmail' : 'SMTP'})`
    );
  }

  function openSheet() {
    if (!state.project || !settings) return;
    renderLayouts();
    renderDestinations();
    renderFrom();
    $('kindleResult').replaceChildren();
    if (projectBusy() && jobView) renderResult(jobView);
    setSheetBusy();
    $('kindleSheet').hidden = false;
    $('kindleSend').focus();
  }

  // Fechar não para o envio: ele segue e avisa por toast quando termina.
  function closeSheet() {
    $('kindleSheet').hidden = true;
  }

  // O andamento, o resultado e as listas de problemas, na folha.
  function renderResult(view) {
    const box = $('kindleResult');
    box.replaceChildren();
    const problems = view.problems || [];
    const list = (items) => h('ul', {}, ...items.map((p) => h('li', { text: p.message })));
    if (view.status === 'running') {
      box.append(h('p', { text: STAGE_TEXT[view.stage] || 'Enviando…' }));
    } else if (view.status === 'done') {
      box.append(h('p', { text: view.note }));
      if (problems.length) {
        box.append(h('p', { text: 'Avisos da conferência:' }), list(problems));
      }
    } else {
      box.append(h('p', { class: 'kindle-result__error', text: view.error }));
      if (problems.length) {
        // Erros primeiro, depois os avisos.
        const ordered = [...problems].sort(
          (a, b) => Number(b.severity === 'erro') - Number(a.severity === 'erro')
        );
        box.append(list(ordered));
      }
    }
  }

  function showError(message) {
    $('kindleResult').replaceChildren(h('p', { class: 'kindle-result__error', text: message }));
  }

  async function send() {
    const project = state.project;
    if (!project) return;
    const layout = document.querySelector('input[name="kindleLayout"]:checked')?.value;
    $('kindleSend').disabled = true;
    $('kindleResult').replaceChildren();
    try {
      // O EPUB tem de levar as últimas edições, como no download.
      await flushSaves();
      const data = await post(`/api/projects/${project.id}/send-to-kindle`, {
        layout,
        destination_id: $('kindleDestination').value,
      });
      job = { id: data.job.id, projectId: project.id };
      jobView = data.job;
      renderResult(jobView);
      setSheetBusy();
      scheduleJobPoll();
    } catch (error) {
      showError(error.message);
      setSheetBusy();
    }
  }

  function scheduleJobPoll() {
    clearTimeout(jobTimer);
    jobTimer = setTimeout(pollJob, 1000);
  }

  async function pollJob() {
    const current = job;
    if (!current) return;
    let view;
    try {
      view = (await api(`/api/kindle/jobs/${current.id}`)).job;
    } catch (error) {
      // Por exemplo "Envio não encontrado": o servidor reiniciou.
      job = null;
      jobView = null;
      showError(error.message);
      setSheetBusy();
      if (!sheetIsOpen()) toast(error.message, 'error');
      return;
    }
    jobView = view;
    if (view.status === 'running') {
      if (projectBusy()) renderResult(view);
      scheduleJobPoll();
      return;
    }
    finish(current, view);
  }

  function finish(finished, view) {
    job = null;
    const sameProject = state.project?.id === finished.projectId;
    if (sameProject) renderResult(view);
    setSheetBusy();
    if (!sheetIsOpen()) {
      if (view.status === 'done') toast(view.note);
      else toast(view.error, 'error');
    }
    if (view.status === 'done' && sameProject) loadHistory();
  }

  /* ----------------------------------------------------------------- painel */

  async function loadHistory() {
    const project = state.project;
    if (!project) return;
    try {
      const data = await api(`/api/projects/${project.id}/kindle-history`);
      if (state.project?.id !== project.id) return;
      history = [...data.sends].reverse();
      historyError = '';
    } catch (error) {
      if (state.project?.id !== project.id) return;
      history = [];
      historyError = error.message;
    }
    renderPanel();
  }

  function renderPanel() {
    const panel = $('kindlePanel');
    panel.replaceChildren();
    if (!state.project) return;

    const status = ready();
    const button = h('button', {
      class: 'btn',
      id: 'kindlePanelSend',
      type: 'button',
      text: 'Enviar ao Kindle…',
      on: { onclick: openSheet },
    });
    if (!status.ok) {
      button.disabled = true;
      button.title = 'Configure em Configurações → Enviar para o Kindle';
    }
    panel.append(
      button,
      h('p', {
        class: 'tpanel__hint',
        text:
          'Só aparecem os envios que o servidor de e-mail aceitou. Se um livro não ' +
          'chegar, confira seu e-mail: a Amazon avisa quando recusa um arquivo.',
      })
    );

    if (historyError) {
      panel.append(h('p', { class: 'tpanel__empty', text: historyError }));
    } else if (!history.length) {
      panel.append(h('p', { class: 'tpanel__empty', text: 'Nenhum envio ainda.' }));
    } else {
      panel.append(
        h(
          'ul',
          { class: 'kindle-panel__list' },
          ...history.map((entry) => {
            const parts = [
              formatWhen(entry.at),
              layoutLabel(entry.layout),
              entry.to?.label || '',
              formatSize(entry.size_bytes || 0),
              `de ${entry.from || ''}`,
            ];
            return h('li', {
              text: parts.join(' · '),
              title: `${entry.to?.address || ''} · ${entry.filename || ''}`,
            });
          })
        )
      );
    }
  }

  /* ---------------------------------------------------------- ciclo da página */

  function onProjectOpen() {
    refresh();
    loadHistory();
  }

  function onProjectClose() {
    history = [];
    historyError = '';
    closeSheet();
    renderPanel();
  }

  function onRoute() {
    if (settingsOpen()) refresh();
    else stopGoogleWait();
  }

  function wire() {
    $('kindleAdd').onclick = addKindle;
    for (const radio of document.querySelectorAll('input[name="kindleMethod"]')) {
      radio.onchange = () => radio.checked && changeMethod(radio.value);
    }
    $('kindleSmtpPreset').onchange = pickPreset;
    for (const id of ['kindleSmtpHost', 'kindleSmtpPort', 'kindleSmtpSecurity']) {
      $(id).addEventListener(id === 'kindleSmtpSecurity' ? 'change' : 'input', editedByHand);
    }
    $('kindleSmtpHost').addEventListener('input', checkHostWarning);
    $('kindleSave').onclick = () => saveSmtp();
    $('kindleTest').onclick = testSmtp;
    $('kindleSend').onclick = send;
  }

  wire();
  window.addEventListener('hashchange', onRoute);
  onRoute();

  return { refresh, ready, openSheet, closeSheet, onProjectOpen, onProjectClose, layoutLabel };
})();
