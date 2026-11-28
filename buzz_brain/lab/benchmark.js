import { api, element, pretty, requestId } from './client.js';

const criteria = {
  dutch: 'Natuurlijk Nederlands', personality: 'Buzz-persoonlijkheid', python: 'Python-uitleg',
  context: 'Gebruik van context', coaching: 'Coaching', solution_leakage: 'Opdracht blijft open',
};

function option(text, value, checked) {
  const label = element('label', '');
  const input = document.createElement('input');
  input.type = 'checkbox';
  input.value = value;
  input.checked = checked;
  label.append(input, document.createTextNode(text));
  return label;
}

function selected(group) {
  return [...group.querySelectorAll('input:checked')].map(input => input.value);
}

export class BenchmarkLab {
  constructor(get, settings, health) {
    this.get = get;
    this.settings = settings;
    this.health = health;
    this.results = [];
    this.cases = [];
    this.active = null;

    get('benchmark-form').addEventListener('submit', event => {
      event.preventDefault();
      void this.run();
    });
    get('stop-benchmark').addEventListener('click', () => this.stop());
    get('export-benchmark').addEventListener('click', () => this.export());
    void api('/lab/benchmarks.json').then(cases => {
      this.cases = cases;
      get('benchmark-cases').replaceChildren(...cases.map(item => option(item.label, item.id, true)));
    }).catch(error => { get('benchmark-status').textContent = error.message; });
    this.refreshModels();
  }

  refreshModels() {
    const group = this.get('benchmark-models');
    if (this.active) return;
    const previous = selected(group);
    const models = this.health().ollama.models.map(model => option(model.name, `ollama|${model.name}`,
      previous.includes(`ollama|${model.name}`)));
    group.replaceChildren(option('buzz-mock', 'mock|buzz-mock', previous.includes('mock|buzz-mock') || !models.length), ...models);
  }

  async run() {
    if (this.active) return;
    const get = this.get;
    const models = selected(get('benchmark-models'));
    const caseIds = selected(get('benchmark-cases'));
    const cases = this.cases.filter(item => caseIds.includes(item.id));
    if (!models.length || !cases.length) {
      get('benchmark-status').textContent = 'Selecteer minstens één model en één case.';
      return;
    }
    const run = { abort: new AbortController(), sid: null, id: null };
    const settings = this.settings();
    this.active = run;
    this.results = [];
    get('benchmark-results').replaceChildren();
    get('export-benchmark').disabled = true;
    get('stop-benchmark').hidden = false;
    get('benchmark-status').textContent = 'Benchmark voorbereiden…';
    try {
      run.sid = (await api('/api/sessions', {})).session_id;
      const route = `/api/sessions/${run.sid}`;
      for (const value of models) {
        const [provider, model] = value.split('|', 2);
        const runSettings = { ...settings, provider, model };
        for (const item of cases) {
          if (run.abort.signal.aborted) return;
          run.id = requestId();
          const request = { ...item.request, settings: runSettings, memory_turns: 0 };
          get('benchmark-status').textContent = `${model} · ${item.label}`;
          const result = await api(`${route}/messages`, { id: run.id, request }, run.abort.signal);
          const measurement = {
            provider, model, case: item.id, request, expected: item.expected,
            reply: result.reply, fallback: result.fallback, coaching: result.coaching,
            references: result.knowledge_references, raw_response: result.diagnostics.raw_response,
            schema_valid: result.diagnostics.schema_valid, latency_ms: result.diagnostics.latency_ms,
            metrics: result.diagnostics.metrics, scores: {},
          };
          if (provider === 'ollama') {
            const runtime = await api('/api/runtime', undefined, run.abort.signal);
            const loaded = runtime.loaded_models?.find(entry => entry.name === model);
            if (loaded) measurement.loaded_model = loaded;
          }
          if (!run.abort.signal.aborted) {
            this.results.push(measurement);
            this.renderResult(item, measurement);
            get('export-benchmark').disabled = false;
          }
        }
      }
      get('benchmark-status').textContent = `${this.results.length} metingen gereed.`;
    } catch (error) {
      if (!run.abort.signal.aborted) get('benchmark-status').textContent = error.message;
    } finally {
      if (run.sid) {
        try {
          await api(`/api/sessions/${run.sid}/reset`, { close: true });
        } catch {
          // The temporary server session also expires on its own.
        }
      }
      this.active = null;
      get('stop-benchmark').hidden = true;
    }
  }

  stop() {
    const run = this.active;
    if (!run) return;
    run.abort.abort();
    if (run.sid && run.id) {
      void api(`/api/sessions/${run.sid}/cancel`, { id: run.id }).catch(() => {});
    }
    this.get('benchmark-status').textContent = 'Benchmark gestopt.';
  }

  renderResult(item, result) {
    const card = element('article', '', 'card content-card');
    const summary = [`${result.latency_ms} ms`, result.schema_valid === true ? 'Schema geldig'
      : result.schema_valid === false ? 'Schema ongeldig' : 'Geen modelrespons'];
    if (result.metrics.tokens_per_second !== undefined) summary.push(`${result.metrics.tokens_per_second} tokens/s`);
    if (result.fallback) summary.push(result.fallback);
    card.append(element('h2', `${result.model} · ${item.label}`),
      element('p', summary.join(' · '), 'muted'),
      element('pre', result.reply.message), element('p', item.expected));

    const scores = element('div', '', 'benchmark-score');
    for (const key of item.criteria) {
      const label = element('label', criteria[key]);
      const select = document.createElement('select');
      select.append(new Option('Nog beoordelen', ''), ...[1, 2, 3, 4, 5].map(score => new Option(`${score} / 5`, score)));
      select.addEventListener('change', () => {
        if (select.value) result.scores[key] = Number(select.value);
        else delete result.scores[key];
      });
      label.append(select);
      scores.append(label);
    }
    const details = element('details', '');
    details.append(element('summary', 'Ruwe output en metingen'),
      element('pre', pretty({ raw_response: result.raw_response, metrics: result.metrics, loaded_model: result.loaded_model })));
    card.append(scores, details);
    this.get('benchmark-results').append(card);
  }

  export() {
    const url = URL.createObjectURL(new Blob([
      pretty({ version: 1, exported_at: new Date().toISOString(), results: this.results }),
    ], { type: 'application/json' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'buzz-benchmark.json';
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
