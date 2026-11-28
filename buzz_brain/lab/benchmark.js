import { api, CANDIDATE_MODELS, DEVELOPMENT_MODEL, element, inferenceSettings, limitOutputTokens,
  preferredLocalModel, pretty, requestId } from './client.js';

const criteria = {
  dutch: 'Natuurlijk Nederlands', personality: 'Buzz-persoonlijkheid', python: 'Technische uitleg',
  context: 'Gebruik van context', coaching: 'Coaching', solution_leakage: 'Opdracht blijft open',
};
const scoreLabels = ['Onbruikbaar', 'Zwak', 'Voldoende', 'Goed', 'Sterk'];
const mock = { name: 'buzz-mock', provider: 'mock' };

function option(text, value, checked, disabled = false) {
  const label = element('label', '');
  const input = document.createElement('input');
  input.type = 'checkbox';
  input.value = value;
  input.checked = checked;
  input.disabled = disabled;
  label.append(input, document.createTextNode(text));
  return label;
}

function selected(group) {
  return [...group.querySelectorAll('input:checked:not(:disabled)')].map(input => input.value);
}

const elapsed = value => value == null ? '—' : `${Math.round(value)} ms`;
const nanos = value => value == null ? null : value / 1e6;
const gib = bytes => `${(bytes / 1024 ** 3).toFixed(2)} GiB`;

function median(results, metric) {
  const values = results.map(item => item.metrics[metric]).filter(Number.isFinite).sort((a, b) => a - b);
  if (!values.length) return null;
  const middle = Math.floor(values.length / 2);
  return values.length % 2 ? values[middle] : (values[middle - 1] + values[middle]) / 2;
}

function summarize(results, cases) {
  const scored = results.filter(item => item.phase !== 'cold');
  const cold = results.find(item => item.phase === 'cold');
  const paired = scored.find(item => item.case === cold?.case && item.metrics.model_resident_before === true);
  const warm = scored.filter(item => item.metrics.model_resident_before === true);
  const expectedScores = cases.reduce((sum, item) => sum + item.criteria.length, 0);
  const values = Object.fromEntries(Object.keys(criteria).map(key =>
    [key, scored.map(item => item.scores[key]).filter(Number.isFinite)]));
  const scores = Object.values(values).flat();
  const mean = items => items.length ? items.reduce((sum, score) => sum + score, 0) / items.length : null;
  const successes = scored.filter(item => item.schema_valid === true).length;
  return {
    attempted: scored.length,
    planned: cases.length,
    schema_successes: successes,
    schema_success_rate: scored.length ? successes / scored.length : null,
    cold_load_ms: nanos(cold?.metrics.load_duration_ns),
    warm_load_ms: nanos(paired?.metrics.load_duration_ns),
    median_warm_first_token_ms: median(warm, 'first_token_ms'),
    median_warm_response_ms: median(warm, 'response_ms'),
    median_warm_tokens_per_second: median(warm, 'tokens_per_second'),
    average_quality: mean(scores),
    quality_scores: scores.length,
    expected_scores: expectedScores,
    quality_by_criterion: Object.fromEntries(Object.entries(values).map(([key, items]) =>
      [key, { average: mean(items), count: items.length }])),
  };
}

export class BenchmarkLab {
  constructor(get, health, beforeRun) {
    this.get = get;
    this.health = health;
    this.beforeRun = beforeRun;
    this.form = get('benchmark-form');
    this.results = [];
    this.cases = [];
    this.active = null;
    this.modelSelectionEdited = false;

    this.form.addEventListener('submit', event => {
      event.preventDefault();
      void this.run();
    });
    this.form.elements.context_window.addEventListener('input', () => limitOutputTokens(this.form));
    limitOutputTokens(this.form);
    get('benchmark-models').addEventListener('change', () => { this.modelSelectionEdited = true; });
    get('stop-benchmark').addEventListener('click', () => this.stop());
    get('export-benchmark').addEventListener('click', () => this.export());
    void api('/lab/benchmarks.json').then(cases => {
      this.cases = cases;
      get('benchmark-cases').replaceChildren(...cases.map(item => option(item.label, item.id, true)));
    }).catch(error => { get('benchmark-status').textContent = error.message; });
    this.refreshModels();
  }

  refreshModels() {
    if (this.active) return;
    const group = this.get('benchmark-models');
    const previous = selected(group);
    const installed = this.health().ollama.models;
    const names = new Set(installed.map(model => model.name));
    const preferred = preferredLocalModel(installed);
    const defaults = [preferred ? `ollama|${preferred}` : 'mock|buzz-mock'];
    const checks = this.modelSelectionEdited ? previous : defaults;
    const models = [...new Set([...CANDIDATE_MODELS, ...names])].map(name => {
      const value = `ollama|${name}`;
      const candidate = name === DEVELOPMENT_MODEL ? ' · ontwikkelmodel' : '';
      const availability = names.has(name) ? '' : ' · niet geïnstalleerd';
      return option(name + candidate + availability, value, checks.includes(value), !names.has(name));
    });
    group.replaceChildren(...models, option('buzz-mock · vaste testreacties', 'mock|buzz-mock', checks.includes('mock|buzz-mock')));
  }

  async run() {
    if (this.active || !this.form.reportValidity()) return;
    const get = this.get;
    const installed = this.health().ollama.models;
    const models = selected(get('benchmark-models')).map(value => {
      const [provider, name] = value.split('|', 2);
      return provider === 'mock' ? mock : { ...installed.find(item => item.name === name), name, provider };
    });
    const caseIds = selected(get('benchmark-cases'));
    const cases = this.cases.filter(item => caseIds.includes(item.id));
    if (!models.length || !cases.length) {
      get('benchmark-status').textContent = 'Selecteer minstens één model en één case.';
      return;
    }
    const run = { abort: new AbortController(), sid: null, id: null };
    const settings = inferenceSettings(this.form);
    this.active = run;
    this.runInfo = { environment: null, settings, cases, models };
    this.results = [];
    get('benchmark-results').replaceChildren();
    get('benchmark-summary').hidden = true;
    get('export-benchmark').disabled = true;
    get('stop-benchmark').hidden = false;
    get('benchmark-status').textContent = 'Benchmark voorbereiden.';
    this.beforeRun();
    try {
      this.runInfo.environment = await api('/api/benchmark/environment', undefined, run.abort.signal);
      run.sid = (await api('/api/sessions', {})).session_id;
      for (const entry of models) {
        const { provider, name: model } = entry;
        const runSettings = { ...settings, provider, model };
        const trials = cases.map((item, index) => ({ item, phase: provider === 'mock' ? null
          : index === cases.length - 1 ? 'warm-last' : 'warm' }));
        if (provider === 'ollama') trials.unshift({ item: cases[0], phase: 'cold' });
        for (const { item, phase } of trials) {
          if (run.abort.signal.aborted) return;
          await this.measure(run, item, runSettings, phase);
        }
      }
      if (!run.abort.signal.aborted) get('benchmark-status').textContent = `${this.results.length} metingen gereed.`;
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

  async measure(run, item, settings, phase) {
    const { provider, model } = settings;
    const request = { ...item.request, settings, memory_turns: 0 };
    const phaseLabel = phase === 'cold' ? 'koud' : 'warm';
    this.get('benchmark-status').textContent = `${model} · ${item.label}${phase ? ` · ${phaseLabel}` : ''}`;
    run.id = requestId();
    const started = performance.now();
    const result = await api(`/api/sessions/${run.sid}/messages`,
      { id: run.id, request, benchmark_phase: phase }, run.abort.signal);
    if (run.abort.signal.aborted) return;
    const diagnostics = result.diagnostics;
    const measurement = {
      provider, model, case: item.id, request, phase, expected: item.expected,
      reply: result.reply, fallback: result.fallback, coaching: result.coaching,
      references: result.knowledge_references, authored_coaching: diagnostics.authored_coaching,
      model_message: diagnostics.model_message, raw_response: diagnostics.raw_response,
      schema_valid: diagnostics.schema_valid, latency_ms: diagnostics.latency_ms,
      client_latency_ms: Math.round(performance.now() - started),
      metrics: diagnostics.metrics, error: diagnostics.error, scores: {},
    };
    this.results.push(measurement);
    this.renderResult(item, measurement);
    this.renderSummary();
    this.get('export-benchmark').disabled = false;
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

  summaries() {
    return this.runInfo.models.map(({ provider, name }) => ({
      provider, model: name,
      ...summarize(this.results.filter(item => item.provider === provider && item.model === name), this.runInfo.cases),
    }));
  }

  renderSummary() {
    const root = this.get('benchmark-summary');
    const table = element('table', '');
    const head = table.createTHead().insertRow();
    for (const title of ['Model', 'JSON-schema', 'Laden koud', 'Laden warm', 'Eerste token warm',
      'Respons warm', 'Tokens/s warm', 'Kwaliteit']) {
      const th = element('th', title);
      th.scope = 'col';
      head.append(th);
    }
    const body = table.createTBody();
    for (const item of this.summaries()) {
      const rate = item.schema_success_rate === null ? '—' : `${Math.round(100 * item.schema_success_rate)}%`;
      const row = body.insertRow();
      const name = element('th', item.model);
      name.scope = 'row';
      row.append(name);
      const values = [
        `${rate} (${item.schema_successes}/${item.attempted}, ${item.planned} gepland)`,
        elapsed(item.cold_load_ms), elapsed(item.warm_load_ms), elapsed(item.median_warm_first_token_ms),
        elapsed(item.median_warm_response_ms), item.median_warm_tokens_per_second?.toFixed(1) ?? '—',
        `${item.average_quality?.toFixed(1) ?? '—'} / 5 (${item.quality_scores}/${item.expected_scores})`,
      ];
      for (const value of values) row.insertCell().textContent = value;
    }
    root.replaceChildren(element('h2', 'Modelvergelijking'), table,
      element('p', 'Warme responstijden en tokens/s zijn medianen. Schema en kwaliteit tellen elke case één keer. Kwaliteit toont het aantal ingevulde beoordelingen.', 'muted'));
    root.hidden = false;
  }

  renderResult(item, result) {
    const card = element('article', '', 'card content-card');
    const metrics = result.metrics;
    const validation = result.schema_valid === true ? 'Schema geldig'
      : result.schema_valid === false ? 'Schema ongeldig' : 'Geen modelrespons';
    const timing = [`Respons ${elapsed(metrics.response_ms ?? result.latency_ms)}`];
    if (metrics.first_token_ms != null) timing.push(`Eerste token ${elapsed(metrics.first_token_ms)}`);
    if (metrics.thinking_enabled && metrics.first_answer_token_ms != null) {
      timing.push(`Eerste antwoordtoken ${elapsed(metrics.first_answer_token_ms)}`);
    }
    if (metrics.tokens_per_second != null) timing.push(`${metrics.tokens_per_second} tokens/s`);
    if (metrics.load_duration_ns != null) timing.push(`Laden ${elapsed(nanos(metrics.load_duration_ns))}`);
    const phase = result.phase === 'cold' ? ' · koud' : result.phase ? ' · warmtest' : '';
    card.append(element('h2', `${result.model} · ${item.label}${phase}`),
      element('p', `${validation} · ${timing.join(' · ')}`, 'muted'));
    if (result.phase?.startsWith('warm') && metrics.model_resident_before !== true) {
      const status = metrics.model_resident_before === false ? 'Model was vooraf niet geladen.' : 'Warme start niet bevestigd.';
      card.append(element('p', status, 'muted'));
    }
    if (result.request.settings.thinking && result.provider === 'ollama' && metrics.thinking_enabled === false) {
      card.append(element('p', 'Dit model ondersteunt de thinking-schakelaar niet.', 'muted'));
    }
    if (metrics.model_released === false) card.append(element('p', 'Ontladen na de laatste case is niet bevestigd.', 'muted'));
    if (result.error) card.append(element('p', result.error, 'muted'));
    const resources = [];
    if (metrics.host_cpu_percent != null) resources.push(`Systeem-CPU ${metrics.host_cpu_percent}% gemiddeld`);
    if (metrics.host_ram_peak_bytes != null) resources.push(`Systeem-RAM ${gib(metrics.host_ram_peak_bytes)} piek`);
    if (metrics.loaded_model?.size != null) resources.push(`Ollama-model ${gib(metrics.loaded_model.size)} geladen`);
    if (metrics.loaded_model?.size_vram != null) resources.push(`GPU-geheugen ${gib(metrics.loaded_model.size_vram)}`);
    if (resources.length) card.append(element('p', resources.join(' · '), 'muted'));
    if (result.model_message) {
      if (result.authored_coaching) card.append(element('p', 'Modelantwoord voor beoordeling', 'muted'));
      card.append(element('pre', result.model_message));
    }
    if (result.authored_coaching || result.fallback) {
      card.append(element('p', 'Reactie aan de cursist', 'muted'), element('pre', result.reply.message));
    }

    if (result.phase !== 'cold') {
      card.append(element('p', item.expected));
      if (result.model_message) this.renderScores(card, item, result);
    }
    const details = element('details', '');
    details.append(element('summary', 'Ruwe output en metingen'), element('pre', pretty({
      raw_response: result.raw_response, metrics, latency_ms: result.latency_ms, client_latency_ms: result.client_latency_ms,
    })));
    card.append(details);
    this.get('benchmark-results').append(card);
  }

  renderScores(card, item, result) {
    const scores = element('div', '', 'benchmark-score');
    for (const key of item.criteria) {
      const label = element('label', criteria[key]);
      const select = document.createElement('select');
      select.append(new Option('Nog beoordelen', ''), ...scoreLabels.map((text, index) => new Option(`${index + 1} · ${text}`, index + 1)));
      select.addEventListener('change', () => {
        if (select.value) result.scores[key] = Number(select.value);
        else delete result.scores[key];
        this.renderSummary();
      });
      label.append(select);
      scores.append(label);
    }
    card.append(scores);
  }

  export() {
    const url = URL.createObjectURL(new Blob([pretty({
      version: 2, exported_at: new Date().toISOString(), ...this.runInfo,
      summary: this.summaries(), results: this.results,
    })], { type: 'application/json' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'buzz-benchmark.json';
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
