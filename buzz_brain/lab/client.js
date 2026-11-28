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
