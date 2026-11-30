// Runs against an isolated Chromium test profile. Set BUZZ_TEST_BROWSER to the browser executable.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function waitFor(check, message, timeout = 10000) {
  const limit = Date.now() + timeout;
  let error;
  while (Date.now() < limit) {
    try {
      const value = await check();
      if (value) return value;
    } catch (cause) {
      error = cause;
    }
    await delay(60);
  }
  throw new Error(message, { cause: error });
}

const executable = process.env.BUZZ_TEST_BROWSER;
assert(executable, 'Set BUZZ_TEST_BROWSER to a Chrome, Chromium or Edge executable.');
const profile = await mkdtemp(join(tmpdir(), 'buzz-brain-smoke-'));
const server = spawn(process.env.BUZZ_TEST_PYTHON || 'python',
  ['-m', 'buzz_brain.server', '--port', '0'], { windowsHide: true });
const browser = spawn(executable, [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
  '--disable-background-networking', '--remote-debugging-port=0',
  `--user-data-dir=${profile}`, 'about:blank',
], { windowsHide: true });
let serverOutput = '';
let browserOutput = '';
server.stdout.on('data', value => { serverOutput += value; });
server.stderr.on('data', value => { serverOutput += value; });
browser.stderr.on('data', value => { browserOutput += value; });
server.on('error', error => { serverOutput += error.message; });
browser.on('error', error => { browserOutput += error.message; });
let socket;
let passed = 0;
const problems = [];

try {
  const url = (await waitFor(() => /http:\/\/127\.0\.0\.1:\d+/.exec(serverOutput), 'Lab did not start.'))[0];
  const port = (await waitFor(async () => {
    const current = await readFile(join(profile, 'DevToolsActivePort'), 'utf8');
    return current.split('\n')[0];
  }, 'Chromium did not start.')).trim();
  const tabs = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const page = tabs.find(tab => tab.type === 'page');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });
  const tasks = new Map();
  let sequence = 0;
  socket.addEventListener('message', event => {
    const reply = JSON.parse(event.data);
    if (reply.method === 'Runtime.exceptionThrown') problems.push(reply.params.exceptionDetails.text);
    if (reply.method === 'Log.entryAdded' && reply.params.entry.level === 'error' &&
        !reply.params.entry.url?.endsWith('favicon.ico')) problems.push(reply.params.entry.text);
    if (reply.id) {
      const task = tasks.get(reply.id);
      tasks.delete(reply.id);
      if (reply.error) task?.reject(new Error(reply.error.message));
      else task?.resolve(reply.result);
    }
  });
  function call(method, params = {}) {
    const id = ++sequence;
    return new Promise((resolve, reject) => {
      tasks.set(id, { resolve, reject });
      socket.send(JSON.stringify({ id, method, params }));
    });
  }
  async function evaluate(expression) {
    const result = await call('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || expression);
    return result.result.value;
  }
  const waitUI = (expression, message) => waitFor(() => evaluate(expression), message);
  const click = selector => evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  const send = message => evaluate(`(() => {
    document.querySelector('#question').value = ${JSON.stringify(message)};
    document.querySelector('#chat').requestSubmit();
  })()`);
  const rotorsSpinning = `(() => {
    const blades = [...document.querySelector('#buzz').shadowRoot.querySelectorAll('.blades')];
    return blades.length === 4 && blades.every(blade => {
      const style = getComputedStyle(blade);
      return style.animationName === 'spin' && style.animationPlayState === 'running';
    });
  })()`;
  async function check(label, action) {
    await action();
    passed++;
    console.log(`PASS ${label}`);
  }
  await call('Runtime.enable');
  await call('Log.enable');
  await call('Page.enable');
  await call('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await call('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'no-preference' }] });
  await call('Page.navigate', { url });
  await waitUI(`customElements.get('buzz-assistant') && document.querySelector('#provider-status').hasAttribute('data-available')`,
    'Lab failed to initialize.');

  // The smoke test always selects the mock, even when run on a developer machine with Ollama.
  await evaluate(`(() => {
    const provider = document.querySelector('[name=provider]');
    provider.value = 'mock';
    provider.dispatchEvent(new Event('change'));
  })()`);
  await check('canonical Buzz renders at desktop width', async () => {
    assert(await evaluate(`document.querySelector('#buzz').shadowRoot.querySelector('svg').getAttribute('viewBox') === '0 0 360 245'`));
    assert(await evaluate(`document.querySelector('#buzz').getBoundingClientRect().width > 100`));
    if (process.env.BUZZ_TEST_CAPTURE) {
      await mkdir(process.env.BUZZ_TEST_CAPTURE, { recursive: true });
      const screenshot = await call('Page.captureScreenshot', { format: 'png' });
      await writeFile(join(process.env.BUZZ_TEST_CAPTURE, 'buzz-lab.png'), Buffer.from(screenshot.data, 'base64'));
    }
  });
  await check('thinking, emotional speech and autonomous behavior restore', async () => {
    await waitUI(rotorsSpinning, 'Rotors did not spin at rest.');
    await evaluate(`window.buzzEvents = []; for (const name of ['buzz-speechstart','buzz-speechend','buzz-moodchange']) {
      document.querySelector('#buzz').addEventListener(name, event => window.buzzEvents.push([name, event.detail]));
    }`);
    await send('Wie ben jij?');
    await waitUI(`document.querySelector('#buzz').state === 'thinking' && ${rotorsSpinning}
      && getComputedStyle(document.querySelector('.pending-dots span')).animationName === 'pending-dot'`,
    'Thinking did not keep the rotors and wait indicator animated.');
    await waitUI(`document.querySelectorAll('.turn.buzz').length === 1
      && !document.querySelector('.turn.pending') && ${rotorsSpinning}
      && window.buzzEvents.some(event => event[0] === 'buzz-speechstart')`, 'Buzz did not speak.');
    assert(await evaluate(`document.querySelector('.turn.buzz').textContent.includes('Ik ben Buzz')`));
    assert(await evaluate(`document.querySelector('#buzz').mood === 'friendly'`));
    await evaluate(`document.querySelector('#buzz').dismissSpeech()`);
    assert(await evaluate(`document.querySelector('#buzz').state === 'idle'
      && document.querySelector('#buzz').personalityStatus.status === 'scheduled'
      && window.buzzEvents.some(event => event[0] === 'buzz-speechend')`));
    await send('Vertel eens een grap.');
    await waitUI(`document.querySelectorAll('.turn.buzz').length === 2
      && document.querySelector('#buzz').face.left?.shape === 'laugh'`, 'Emotional face did not render.');
    await evaluate(`document.querySelector('#buzz').dismissSpeech()`);
  });
  await check('cancellation and overlapping requests', async () => {
    await send('Oude aanvraag');
    assert.equal(await evaluate(`document.querySelectorAll('.turn.pending').length`), 1);
    await click('#stop');
    assert.equal(await evaluate(`document.querySelectorAll('.turn.pending').length`), 0);
    await delay(850);
    assert.equal(await evaluate(`document.querySelectorAll('.turn.buzz').length`), 2);
    await send('Te vervangen aanvraag');
    await send('Wat betekenen vx en vy?');
    assert.equal(await evaluate(`document.querySelectorAll('.turn.pending').length`), 1);
    await waitUI(`document.querySelectorAll('.turn.buzz').length === 3 && !document.querySelector('.turn.pending')`,
      'Newest response did not arrive or left a pending turn.');
    assert(await evaluate(`document.querySelector('.turn.buzz:last-child').textContent.includes('snelheid langs x')`));
    await evaluate(`document.querySelector('#buzz').dismissSpeech()`);
  });
  await check('quiet mode and both themes', async () => {
    await click('#quiet');
    assert(await evaluate(`document.querySelector('#buzz').state === 'quiet'`));
    await send('Wie ben jij?');
    assert(await evaluate(`!${rotorsSpinning}
      && getComputedStyle(document.querySelector('.pending-dots span')).animationName === 'none'`));
    await waitUI(`document.querySelectorAll('.turn.buzz').length === 4`, 'Quiet response did not arrive.');
    assert(await evaluate(`document.querySelector('#buzz').state === 'quiet'`));
    await click('[data-panel=inspector]');
    assert(await evaluate(`document.querySelector('#parsed-output').textContent.includes('"typing": false')`));
    await click('[data-panel=conversation]');
    await click('#quiet');
    await call('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });
    await waitUI(`matchMedia('(prefers-reduced-motion: reduce)').matches && !${rotorsSpinning}`, 'Reduced motion did not stop the rotors.');
    await send('Test voor minder beweging');
    assert(await evaluate(`getComputedStyle(document.querySelector('.pending-dots span')).animationName === 'none'`));
    await click('#stop');
    await call('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'no-preference' }] });
    const theme = await evaluate(`document.documentElement.dataset.theme`);
    await click('#theme');
    assert.notEqual(await evaluate(`document.documentElement.dataset.theme`), theme);
    await click('#theme');
    assert.equal(await evaluate(`document.documentElement.dataset.theme`), theme);
  });
  await check('knowledge, memory reset and mobile layout', async () => {
    await click('[data-panel=knowledge]');
    await waitUI(`document.querySelector('#knowledge-meta').textContent.includes('cursuscommit')`, 'Knowledge panel did not load.');
    await click('[data-panel=memory]');
    await waitUI(`document.querySelector('#memory-data').textContent.includes('Ik ben Buzz')`, 'Memory did not load.');
    await click('#clear-memory');
    await waitUI(`document.querySelector('#memory-data').textContent === '[]'`, 'Memory was not cleared.');
    await click('[data-panel=conversation]');
    await call('Emulation.setDeviceMetricsOverride', {
      width: 390, height: 844, deviceScaleFactor: 1, mobile: true,
      screenWidth: 390, screenHeight: 844,
    });
    assert(await evaluate(`document.documentElement.scrollWidth <= 390 && !document.querySelector('#welcome').hidden`));
  });
  await check('benchmark cases run and enable export', async () => {
    await click('[data-panel=benchmark]');
    await waitUI(`document.querySelectorAll('#benchmark-cases input').length === 6`, 'Benchmark cases did not load.');
    assert.deepEqual(await evaluate(`[...document.querySelectorAll('#benchmark-models input')].slice(0, 6).map(node => node.value)`), [
      'ollama|qwen3.5:0.8b', 'ollama|qwen3:1.7b', 'ollama|qwen3.5:2b',
      'ollama|llama3.2:3b', 'ollama|qwen3:4b', 'ollama|qwen3.5:4b',
    ]);
    assert.deepEqual(await evaluate(`(() => {
      const fields = document.querySelector('#benchmark-form').elements;
      return [fields.gpu_acceleration.value, fields.cpu_threads.valueAsNumber,
        fields.context_window.valueAsNumber, fields.max_tokens.valueAsNumber, fields.thinking.checked];
    })()`), ['off', 4, 2048, 160, false]);
    await evaluate(`(() => {
      for (const input of document.querySelectorAll('#benchmark-models input')) input.checked = input.value.startsWith('mock|');
      for (const input of document.querySelectorAll('#benchmark-cases input')) input.checked = input.value === 'identity';
      document.querySelector('#benchmark-form').elements.cpu_threads.value = 8;
      document.querySelector('#benchmark-form').requestSubmit();
    })()`);
    await waitUI(`!document.querySelector('#export-benchmark').disabled`, 'Benchmark did not finish.');
    assert(await evaluate(`document.querySelector('#benchmark-results').textContent.includes('Schema geldig')`));
    assert(await evaluate(`document.querySelector('#benchmark-summary').textContent.includes('100% (1/1')`));
    await evaluate(`(() => {
      const score = document.querySelector('#benchmark-results select');
      score.value = '4';
      score.dispatchEvent(new Event('change'));
    })()`);
    assert(await evaluate(`document.querySelector('#benchmark-summary').textContent.includes('4.0 / 5 (1/2)')`));
    const exported = await evaluate(`(async () => {
      const originalCreate = URL.createObjectURL;
      const originalClick = HTMLAnchorElement.prototype.click;
      let contents;
      URL.createObjectURL = blob => {
        contents = blob.text();
        return originalCreate.call(URL, blob);
      };
      HTMLAnchorElement.prototype.click = () => {};
      try {
        document.querySelector('#export-benchmark').click();
        return JSON.parse(await contents);
      } finally {
        URL.createObjectURL = originalCreate;
        HTMLAnchorElement.prototype.click = originalClick;
      }
    })()`);
    assert.equal(exported.settings.cpu_threads, 8);
    assert.equal(exported.summary[0].schema_success_rate, 1);
    assert.equal(exported.results[0].scores.dutch, 4);
  });
  assert.deepEqual(problems, []);
  console.log(`${passed} browser checks passed.`);
} catch (error) {
  console.error(serverOutput.trim(), browserOutput.trim());
  console.error(error);
  process.exitCode = 1;
} finally {
  socket?.close();
  browser.kill();
  server.kill();
}
