import { BUZZ_EVENTS, CharacterBridge } from './character-bridge.js';
import { api, element, inferenceSettings, limitOutputTokens, preferredLocalModel, pretty, requestId } from './client.js';
import { BenchmarkLab } from './benchmark.js';

const $ = id => document.getElementById(id);
const forms = {
  chat: $('chat'),
  model: $('model-form'),
  personality: $('personality-form'),
  context: $('context-form'),
  knowledge: $('knowledge-form'),
};
const stateLabels = {
  idle: 'In rust', thinking: 'Denkt na', guiding: 'Begeleidt',
  'offering-help': 'Biedt hulp', quiet: 'Stil', sleeping: 'Slaapt',
  celebrating: 'Viert', hidden: 'Verborgen',
};
const emotionLabels = {
  friendly: 'Vriendelijk', thinking: 'Peinzend', excited: 'Enthousiast', confused: 'Verward',
  concerned: 'Bezorgd', proud: 'Trots', hint: 'Nieuwsgierig', focused: 'Gefocust', sleeping: 'Slaperig',
};
const modelForm = forms.model.elements;
const personality = forms.personality.elements;
const context = forms.context.elements;
const buzz = $('buzz');
const bridge = new CharacterBridge(buzz, {
  stage: $('stage'), avoid: [forms.chat, $('history')],
  targets: { code_editor: context.code, console: context.console, lesson: $('context-summary') },
  log,
});
let active = null;
let session = null;
let resetting = false;
let health = { ollama: { available: false, models: [] }, mock: { models: [{ name: 'buzz-mock' }] } };
let chosenOllama = '';
let canonicalPrompt = '';
let lastResult = null;
let knowledgeRequest = 0;
const benchmark = new BenchmarkLab($, () => health, () => {
  if (active) stopChat('Benchmark gestart');
});

function log(source, detail) {
  const event = element('li', '');
  const time = element('time', new Date().toLocaleTimeString('nl-NL', { hour12: false }));
  event.append(time, document.createTextNode(`${source} · ${detail}`));
  $('event-log').prepend(event);
  const items = $('event-log').children;
  if (items.length > 100) items[items.length - 1].remove();
}

for (const [key, name] of Object.entries(BUZZ_EVENTS)) {
  if (['position', 'depth', 'face', 'sceneSchedule'].includes(key)) continue;
  buzz.addEventListener(name, ({ detail }) => {
    if (key === 'state') $('character-state').textContent = stateLabels[detail.state] || detail.state;
    if (key === 'mood') $('character-emotion').textContent = emotionLabels[detail.mood] || detail.mood;
    if (key === 'interact') {
      if (!$('panel-conversation').hidden) $('question').focus();
    }
    log('Buzz', `${key} ${detail.state || detail.mood || detail.name || detail.reason || ''}`.trim());
  });
}

function openPanel(name) {
  const panel = $(`panel-${name}`);
  if (!panel) return;
  for (const item of document.querySelectorAll('.panel')) item.hidden = item !== panel;
  for (const button of document.querySelectorAll('[data-panel]')) {
    if (button.dataset.panel === name) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  bridge.setVisible(name === 'conversation');
  if (name === 'knowledge') void showKnowledge();
  if (name === 'memory') void showMemory();
}

function setTheme(theme) {
  const dark = theme === 'dark';
  document.documentElement.dataset.theme = theme;
  $('theme').setAttribute('aria-pressed', String(dark));
  $('theme').textContent = dark ? 'Licht thema' : 'Donker thema';
  localStorage.setItem('buzz-lab-theme', theme);
}
setTheme(localStorage.getItem('buzz-lab-theme') ||
  (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));

function modelSettings() {
  return {
    provider: modelForm.provider.value, model: modelForm.model.value,
    ...inferenceSettings(forms.model),
  };
}

function updateModelList() {
  const provider = modelForm.provider.value;
  const models = health[provider].models;
  const selected = provider === 'ollama' ? chosenOllama || preferredLocalModel(models) : 'buzz-mock';
  modelForm.model.replaceChildren(...models.map(model => new Option(model.name, model.name)));
  if (models.some(model => model.name === selected)) modelForm.model.value = selected;
  const status = health.ollama;
  $('model-info').textContent = provider === 'mock'
    ? 'Vaste testreacties. Kies Ollama voor een lokaal taalmodel.'
    : models.length ? `${models.length} modellen lokaal geïnstalleerd.`
      : status.available ? 'Ollama draait. Installeer een model met ollama pull.'
        : 'Ollama is onbereikbaar. Start Ollama en vernieuw de lijst.';
  $('active-model').textContent = modelForm.model.value || 'Kies een model';
}

async function refreshModels(preferOllama = false) {
  try {
    health = await api('/api/health');
    const status = health.ollama;
    $('provider-status').dataset.available = String(status.available);
    $('provider-status').lastChild.textContent = status.available
      ? ` Ollama · ${status.models.length} lokaal` : ' Ollama offline';
    const preferred = preferredLocalModel(status.models);
    if (preferOllama && preferred && !active) {
      modelForm.provider.value = 'ollama';
      chosenOllama = preferred;
    }
    updateModelList();
    benchmark.refreshModels();
    log('Provider', status.available ? `Ollama · ${status.models.length} modellen` : 'Ollama onbereikbaar');
  } catch (error) {
    $('provider-status').lastChild.textContent = ' Lab-server onbereikbaar';
    log('Provider', error.message);
  }
}

function currentRequest(message) {
  const data = Object.fromEntries(new FormData(forms.context));
  for (const key of ['objectives', 'completed_checkpoints', 'previous_hints']) {
    data[key] = data[key].split('\n').map(line => line.trim()).filter(Boolean);
  }
  data.allowed_hint_level = Number(data.allowed_hint_level);
  data.cursor_line = data.cursor_line ? Number(data.cursor_line) : null;
  const voice = Object.fromEntries(new FormData(forms.personality));
  if (voice.developer_prompt === canonicalPrompt) voice.developer_prompt = '';
  return {
    ...voice,
    message, context: data, settings: modelSettings(),
    memory_turns: $('memory-turns').valueAsNumber,
  };
}

async function sessionId() {
  if (!session) {
    session = api('/api/sessions', {}).then(result => result.session_id).catch(error => {
      session = null;
      throw error;
    });
  }
  return session;
}

function appendTurn(role, message) {
  $('welcome').hidden = true;
  const row = element('article', '', `turn ${role}`);
  row.append(element('strong', role === 'user' ? 'Jij' : 'Buzz'), document.createTextNode(message));
  $('history').append(row);
  $('history').scrollTop = $('history').scrollHeight;
  return row;
}

function showPendingResponse() {
  const row = appendTurn('pending', 'Denkt na');
  const dots = element('span', '', 'pending-dots');
  dots.append(document.createElement('span'), document.createElement('span'), document.createElement('span'));
  row.append(dots);
  // The composer's status already announces the wait.
  row.setAttribute('aria-hidden', 'true');
  return row;
}

function inspect(result, decision) {
  lastResult = result;
  const details = result.diagnostics;
  const validation = details.schema_valid === true ? 'Schema geldig'
    : details.schema_valid === false ? 'Schema ongeldig'
      : details.model_requested ? 'Geen modelrespons' : 'Vaste reactie';
  const latency = `${details.latency_ms} ms`;
  const summary = [validation, latency, result.fallback ? `fallback: ${result.fallback}` : null,
    details.authored_coaching ? 'vaste coaching' : null].filter(Boolean).join(' · ');
  $('inspection-summary').textContent = summary;
  $('inspection-details').hidden = false;
  $('parsed-output').textContent = pretty({
    ...result.reply, character: decision, coaching: result.coaching,
    knowledge_references: result.knowledge_references, metrics: details.metrics,
    fallback: result.fallback, error: details.error,
  });
  $('raw-output').textContent = details.raw_response ?? 'Geen ruwe respons beschikbaar.';
  $('input-output').textContent = pretty(details.model_input);
  $('knowledge-input').textContent = pretty({
    passages: result.knowledge_references, model_input: details.model_input,
  });
  $('response-summary').textContent = summary;
}

function stopChat(status = 'Gestopt') {
  const previous = active;
  active = null;
  bridge.stop();
  $('stop').hidden = true;
  if (!previous) return;
  previous.pending.remove();
  previous.abort.abort();
  if (previous.sid) {
    void api(`/api/sessions/${previous.sid}/cancel`, { id: previous.id }).catch(error => log('Provider', error.message));
  }
  $('chat-status').textContent = status;
  log('Provider', status);
}

async function sendChat(message) {
  if (resetting) return;
  if (benchmark.active) {
    $('chat-status').textContent = 'Wacht tot de benchmark klaar is.';
    return;
  }
  if (![forms.model, forms.context, forms.personality].every(form => form.checkValidity()) ||
      !$('memory-turns').checkValidity()) {
    $('chat-status').textContent = 'Controleer modelinstellingen, context en geheugenlimiet.';
    return;
  }
  const request = currentRequest(message);
  if (!request.settings.model) {
    $('chat-status').textContent = 'Selecteer een model of kies de mock-provider.';
    return;
  }
  stopChat('Vervangen door nieuw bericht');
  $('question').value = '';
  appendTurn('user', message);
  const turn = { id: requestId(), abort: new AbortController(), sid: null, pending: showPendingResponse() };
  active = turn;
  const ticket = bridge.begin(turn.id);
  $('stop').hidden = false;
  $('chat-status').textContent = 'Buzz denkt na…';
  log('Provider', `${request.settings.provider} · ${request.settings.model}`);
  log('Context', request.context.lesson || 'Geen actieve les');

  try {
    const sid = await sessionId();
    if (active !== turn) return;
    turn.sid = sid;
    const result = await api(`/api/sessions/${sid}/messages`, { id: turn.id, request }, turn.abort.signal);
    if (active !== turn || document.hidden) return;
    appendTurn('buzz', result.reply.message);
    const decision = bridge.speak(ticket, result);
    inspect(result, decision);
    log('Validator', result.fallback || (result.diagnostics.model_requested ? 'Schema geldig' : 'Vaste reactie'));
    if (result.coaching) log('Coaching', `${result.coaching.type} · niveau ${result.coaching.hint_level}`);
    log('Context', `${result.knowledge_references.length} passages · ${result.diagnostics.input_bytes} bytes`);
    log('Geheugen', `Beurt verwerkt · limiet ${request.memory_turns}`);
    $('chat-status').textContent = result.fallback ? 'Vaste reactie gebruikt' : 'Gereed';
  } catch (error) {
    if (active !== turn) return;
    bridge.stop();
    if (error.status === 404) session = null;
    $('chat-status').textContent = error.message;
    log('Provider', error.message);
  } finally {
    if (active === turn) {
      active = null;
      turn.pending.remove();
      $('stop').hidden = true;
    }
  }
}

function resetInspector() {
  lastResult = null;
  $('inspection-summary').textContent = 'Stuur een bericht om een respons te bekijken.';
  $('inspection-details').hidden = true;
  $('response-summary').textContent = 'Wacht op een bericht';
  $('knowledge-input').textContent = 'Wacht op een bericht.';
  for (const id of ['parsed-output', 'input-output', 'raw-output']) $(id).textContent = '';
}

async function resetSession(clearContext = false) {
  if (resetting) return;
  resetting = true;
  stopChat();
  const previous = session;
  session = null;
  $('history').querySelectorAll('.turn').forEach(node => node.remove());
  $('welcome').hidden = false;
  $('question').value = '';
  $('chat-status').textContent = 'Gereed';
  resetInspector();
  $('event-log').replaceChildren();
  if (clearContext) forms.context.reset();
  updateContextSummary();
  try {
    if (previous) await api(`/api/sessions/${await previous}/reset`, { close: true });
    log('Geheugen', 'Sessie gewist');
  } catch (error) {
    if (error.status !== 404) {
      $('chat-status').textContent = 'Lokale server bevestigde het wissen niet.';
      log('Geheugen', error.message);
    }
  } finally {
    resetting = false;
    if (!$('panel-memory').hidden) void showMemory();
  }
}

async function showMemory() {
  const seenSession = session;
  try {
    const data = seenSession ? await api(`/api/sessions/${await seenSession}`) : { turns: [], busy: false };
    if (seenSession !== session) return;
    $('memory-size').textContent = `${data.turns.length} beurten${lastResult ? ` · laatste modelinput ${lastResult.diagnostics.input_bytes} bytes` : ''}`;
    $('memory-data').textContent = pretty(data.turns);
  } catch (error) {
    $('memory-size').textContent = error.message;
    $('memory-data').textContent = '';
  }
}

async function showKnowledge() {
  const order = ++knowledgeRequest;
  const query = new URLSearchParams(new FormData(forms.knowledge));
  try {
    const data = await api(`/api/knowledge?${query}`);
    if (order !== knowledgeRequest) return;
    $('knowledge-meta').textContent = `${data.passages.length} passages · cursuscommit ${data.version.slice(0, 12)}`;
    $('knowledge-list').replaceChildren(...data.passages.map(passage => {
      const item = element('article', '', 'card content-card');
      item.append(element('h2', passage.heading), element('p', `${passage.path} · ${passage.id}`, 'source-meta'),
        element('pre', passage.text));
      return item;
    }));
    if (!data.passages.length) {
      $('knowledge-list').append(element('p', 'Geen passages gevonden. Zoek op een andere term of laad een lokale cursussnapshot.', 'muted'));
    }
  } catch (error) {
    if (order === knowledgeRequest) $('knowledge-meta').textContent = error.message;
  }
}

function updateContextSummary() {
  $('context-summary').textContent = context.lesson.value || context.challenge.value || 'Geen les geselecteerd';
}

function setMode(mode) {
  if (active) stopChat('Gespreksmodus gewijzigd');
  $('quick-mode').value = mode;
  personality.mode.value = mode;
}

document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.panel || button.dataset.open) openPanel(button.dataset.panel || button.dataset.open);
  if (button.dataset.prompt) {
    openPanel('conversation');
    $('question').value = button.dataset.prompt;
    $('question').focus();
  }
});

forms.chat.addEventListener('submit', event => {
  event.preventDefault();
  const message = $('question').value.trim();
  if (message) void sendChat(message);
});
$('question').addEventListener('keydown', event => {
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.isComposing) forms.chat.requestSubmit();
});
$('theme').addEventListener('click', () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));
$('quiet').addEventListener('click', () => {
  bridge.setQuiet(!bridge.quiet);
  $('quiet').setAttribute('aria-pressed', String(bridge.quiet));
});
$('stop').addEventListener('click', () => stopChat());
$('new-session').addEventListener('click', () => void resetSession());
$('clear-memory').addEventListener('click', () => void resetSession(true));
$('clear-events').addEventListener('click', () => $('event-log').replaceChildren());
$('refresh-models').addEventListener('click', () => void refreshModels());
$('refresh-benchmark-models').addEventListener('click', () => void refreshModels());
modelForm.context_window.addEventListener('input', () => limitOutputTokens(forms.model));
limitOutputTokens(forms.model);
$('refresh-runtime').addEventListener('click', async () => {
  try {
    const result = await api('/api/runtime');
    $('runtime-data').textContent = result.loaded_models?.length
      ? pretty(result.loaded_models.map(model => ({ model: model.name, loaded_bytes: model.size, vram_bytes: model.size_vram })))
      : 'Geen geladen modellen gemeten.';
  } catch (error) {
    $('runtime-data').textContent = error.message;
  }
});
modelForm.provider.addEventListener('change', updateModelList);
modelForm.model.addEventListener('change', () => {
  if (modelForm.provider.value === 'ollama') chosenOllama = modelForm.model.value;
  $('active-model').textContent = modelForm.model.value;
});
personality.preset.addEventListener('change', () => bridge.setPreset(personality.preset.value));
personality.mode.addEventListener('change', () => setMode(personality.mode.value));
$('quick-mode').addEventListener('change', () => setMode($('quick-mode').value));
$('reset-personality').addEventListener('click', () => {
  forms.personality.reset();
  personality.developer_prompt.value = canonicalPrompt;
  setMode(personality.mode.value);
  bridge.setPreset(personality.preset.value);
});
$('clear-context').addEventListener('click', () => {
  if (active) stopChat('Lescontext gewijzigd');
  forms.context.reset();
  updateContextSummary();
});
forms.context.addEventListener('input', () => {
  if (active) stopChat('Lescontext gewijzigd');
  updateContextSummary();
});
forms.knowledge.addEventListener('submit', event => {
  event.preventDefault();
  void showKnowledge();
});
$('reload-knowledge').addEventListener('click', async () => {
  try {
    await api('/api/knowledge/reload', {});
    await showKnowledge();
  } catch (error) {
    $('knowledge-meta').textContent = error.message;
  }
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stopChat('Tabblad op de achtergrond');
  else bridge.updateAutonomy();
});

void refreshModels(true);
void api('/api/personality').then(data => {
  canonicalPrompt = data.canonical;
  if (!personality.developer_prompt.value) personality.developer_prompt.value = canonicalPrompt;
}).catch(error => log('Personality', error.message));
