export class APIError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export async function api(path, body, signal) {
  const response = await fetch(path, {
    signal,
    ...(body === undefined ? {} : {
      method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' },
    }),
  });
  const data = await response.json();
  if (!response.ok) throw new APIError(data.error || 'Aanvraag mislukt.', response.status);
  return data;
}

export function requestId() {
  return crypto.randomUUID().replaceAll('-', '');
}

export function element(tag, text, className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

export const pretty = value => JSON.stringify(value, null, 2);

export const DEVELOPMENT_MODEL = 'qwen3.5:2b';
export const CANDIDATE_MODELS = ['qwen3.5:0.8b', 'qwen3:1.7b', DEVELOPMENT_MODEL, 'llama3.2:3b', 'qwen3:4b', 'qwen3.5:4b'];

export function preferredLocalModel(models) {
  return [DEVELOPMENT_MODEL, ...CANDIDATE_MODELS].find(name => models.some(model => model.name === name));
}

export function inferenceSettings(form) {
  const fields = form.elements;
  return {
    temperature: fields.temperature.valueAsNumber,
    context_window: fields.context_window.valueAsNumber,
    max_tokens: fields.max_tokens.valueAsNumber,
    timeout_seconds: fields.timeout_seconds.valueAsNumber,
    cpu_threads: fields.cpu_threads.valueAsNumber,
    gpu_acceleration: fields.gpu_acceleration.value === 'auto',
    thinking: fields.thinking.checked,
  };
}

export function limitOutputTokens(form) {
  const { context_window, max_tokens } = form.elements;
  max_tokens.max = Math.min(1024, Math.floor(context_window.valueAsNumber / 3) || 1024);
}
