// Browser integration fault tests with fictional mock responses, not live DCR/model evaluation.
// Build first, then: node preview/reliability.mjs [/tmp/dcr-reliability-ui]
// DCR_RELIABILITY_STATIC_DIR may point at a temporary Vite build to preserve static/demo.
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATIC = path.resolve(process.env.DCR_RELIABILITY_STATIC_DIR || path.join(HERE, '../../static/demo'));
const OUT = path.resolve(process.argv[2] || '/tmp/dcr-reliability-ui');
fs.mkdirSync(OUT, { recursive: true });
const requests = [];
const sessions = new Map();
const checks = [];
const sockets = new Set();
const FIELD = { id: 'Form0:A5', type: 'longtext', label: 'Describe the fictional example',
  help: { html: '<p>Only a fictional demonstration.</p>', related: [{ id: 'FAQ_23', question: 'Mock documentation example' }] } };
const VIEW = { application: true, status: 'question', field: FIELD, prompt_id: 'field-1',
  answers: [{ id: 'Form0:Email', label: 'Email', value: 'fictional@example.invalid', type: 'email' }], form: [] };
const EMAIL = { ...VIEW, field: { id: 'Form0:Email', type: 'email', label: 'Fictional email address' },
  prompt_id: 'email-1', answers: [] };
const reliability = { reliability: true, turn_timeout_seconds: 0.05 };
const welcome = { faq: true, retrieval: true, status: 'welcome', response: '<p>Fictional welcome.</p>',
  examples: [{ id: 'FAQ_23', question: 'Mock documentation example' }], ...reliability };
function result(panel) {
  return panel ? { ...VIEW, ...reliability, answered: true, faq_id: 'FAQ_23',
    faq_question: 'Recovered fictional answer', faq_response: '<p>Recovered accepted answer.</p>' }
    : { faq: true, retrieval: true, status: 'answer', ...reliability,
      answer: { faq_id: 'FAQ_23', question: 'Recovered fictional answer', html: '<p>Recovered accepted answer.</p>' } };
}
function paused(panel) {
  return { ...(panel ? VIEW : { faq: true, retrieval: true }), ...reliability, status: 'timeout',
    response: 'The fictional dependency timed out. Progress is preserved.', recovery_required: true,
    failure: { code: 'timeout', stage: 'dcr_write', retryable: false } };
}
function send(res, status, body) {
  res.writeHead(status, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(body));
}
const server = http.createServer((req, res) => {
  if (req.url.split('?')[0] === '/api/config') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ default_graph_id: '1' })); return;
  }
  const url = new URL(req.url, 'http://test');
  if (url.pathname.startsWith('/application/') || ['/init', '/chat', '/api/conversation/recover'].includes(url.pathname)) {
    let raw = '';
    req.on('data', chunk => { raw += chunk; });
    req.on('end', () => {
      const body = JSON.parse(raw || '{}');
      const sid = req.headers['x-session-id'];
      const session = sessions.get(sid) || { panel: url.pathname.startsWith('/application/'), recoveries: 0,
        cache: new Map(), logicalExecutions: 0 };
      sessions.set(sid, session);
      const requestId = req.headers['x-conversation-request-id'];
      requests.push({ method: req.method, path: url.pathname, sid, requestId, body });
      if (!requestId) return send(res, 400, { error: 'Missing conversation request ID.' });
      const cached = session.cache.get(requestId);
      if (cached) {
        if (cached.input !== raw) return send(res, 409, { error: 'Conflicting request ID.' });
        return send(res, cached.status, cached.body);
      }
      if (url.pathname === '/init') return send(res, 200, welcome);
      if (url.pathname === '/application/init') return send(res, 200, { ...EMAIL, ...reliability });
      if (url.pathname === '/application/answer' && body.value === 'fictional@example.invalid') return send(res, 200, { ...VIEW, ...reliability });
      if (url.pathname === '/api/conversation/recover') {
        session.recoveries++;
        if (session.mode === 'paused' && session.recoveries === 1) return send(res, 409, paused(session.panel));
        return send(res, 200, { ...(session.panel ? { application: true } : { faq: true, retrieval: true }),
          ...reliability, status: 'recovered', response: 'Session checked.', recovery_required: false,
          last_response: session.accepted, ...(session.panel ? { session_view: VIEW } : {}) });
      }
      if (['/chat', '/application/ask'].includes(url.pathname)) {
        session.logicalExecutions++;
        session.mode = body.message;
        session.accepted = result(session.panel);
        session.cache.set(requestId, { input: raw, status: body.message === 'paused' ? 504 : 200,
          body: body.message === 'paused' ? paused(session.panel) : session.accepted });
        if (body.message === 'paused') return send(res, 504, paused(session.panel));
        if (body.message === 'replay') return res.destroy(); // Native Chromium retry must reuse the cached operation.
        if (body.message === 'lost') {
          // Lose an accepted response mid-body. A separate pre-header socket
          // failure experiment revealed Chromium may replay POSTs itself;
          // callers therefore also need server-side request-ID deduplication.
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.flushHeaders(); res.write('{"partial":');
          setTimeout(() => res.destroy(), 30);
          return;
        }
        if (body.message === 'abort') return; // Hold until the browser's AbortController fires.
        return send(res, 200, result(session.panel));
      }
      return send(res, 500, { error: 'Unexpected write during reliability test.' });
    });
    return;
  }
  const relative = url.pathname.startsWith('/static/demo/') ? url.pathname.slice('/static/demo/'.length) : 'index.html';
  const file = path.resolve(STATIC, relative);
  if (!file.startsWith(STATIC + path.sep) && file !== path.join(STATIC, 'index.html')) return send(res, 403, {});
  const types = { '.js': 'text/javascript', '.css': 'text/css', '.gif': 'image/gif', '.svg': 'image/svg+xml' };
  try { res.writeHead(200, { 'Content-Type': types[path.extname(file)] || 'text/html' }); res.end(fs.readFileSync(file)); }
  catch { res.writeHead(404); res.end(); }
});
server.on('connection', socket => { sockets.add(socket); socket.on('close', () => sockets.delete(socket)); });
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
function check(condition, name) { assert.ok(condition, name); checks.push(name); console.log(`PASS ${name}`); }
try {
  for (const panel of [false, true]) {
    for (const mode of ['paused', 'lost', 'abort', 'replay', ...(panel ? ['edit'] : [])]) {
      const name = `${panel ? 'Help' : 'FAQ'} ${mode}`;
      const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.route('**/fonts.googleapis.com/**', route => route.abort());
      if (panel) await page.addInitScript(() => sessionStorage.setItem('application-demo-continue', 'yes'));
      await page.goto(`${base}/${panel ? 'application' : 'demo'}?graphid=1`);
      if (panel) {
        await page.getByRole('button', { name: 'Start the application', exact: true }).click();
        await page.getByLabel(EMAIL.field.label).fill('fictional@example.invalid');
        await page.getByRole('button', { name: 'Send', exact: true }).click();
        await page.getByLabel(FIELD.label).waitFor();
      }
      else await page.getByRole('button', { name: 'Open SU-support' }).click();
      const input = panel ? page.getByLabel('Your question', { exact: true }) : page.getByLabel('Message SU-support');
      await input.waitFor({ state: 'visible' });
      await page.waitForFunction(() => {
        const box = document.querySelector('#hp-input, .support-composer input');
        return box && !box.disabled;
      });
      if (panel) await page.getByLabel(FIELD.label).fill('Unsent fictional field draft');
      if (mode === 'edit') {
        await page.getByRole('button', { name: 'Change answer: fictional@example.invalid', exact: true }).click();
        await page.locator('.ap-edit-box input').fill('edited-fictional@example.invalid');
      }
      await page.clock.install();
      await input.fill(mode === 'edit' ? 'paused' : mode);
      const before = requests.length;
      await input.press('Enter');
      if (mode === 'replay') {
        await page.getByText('Recovered accepted answer.', { exact: true }).waitFor();
        const wires = requests.slice(before).filter(r => r.path === (panel ? '/application/ask' : '/chat'));
        check(wires.length >= 2, `${name}: native browser POST replay exercised`);
        check(wires.every(r => r.requestId && r.requestId === wires[0].requestId), `${name}: native replay retains operation ID`);
        check(sessions.get(wires[0].sid).logicalExecutions === 1, `${name}: deduplication prevents duplicate logical execution`);
        check(await input.isEnabled(), `${name}: replayed accepted response hydrates normally`);
        check(errors.length === 0, `${name}: no browser exceptions`);
        await page.close();
        continue;
      }
      if (mode === 'abort') {
        await page.waitForFunction(() => document.querySelector('[aria-label="SU-support is replying"], [aria-label="Searching the FAQ"]'));
        await page.clock.runFor(6000);
      }
      await page.getByRole('button', { name: 'Check session status', exact: true }).waitFor();
      check(await input.isDisabled(), `${name}: composer paused`);
      const log = panel ? page.locator('.hp-scroll') : page.locator('.support-messages');
      check(await log.getByText(mode === 'edit' ? 'paused' : mode, { exact: true }).isVisible(), `${name}: sent message preserved`);
      if (panel) {
        if (mode === 'edit') {
          check(await page.locator('.ap-edit-box input').inputValue() === 'edited-fictional@example.invalid', `${name}: unsaved edit draft preserved`);
          check(await page.locator('.ap-edit-box input').isDisabled(), `${name}: existing edit input blocked`);
          check(await page.getByRole('button', { name: 'Save change', exact: true }).isDisabled(), `${name}: edit submit blocked`);
        } else {
          check(await page.getByLabel(FIELD.label).inputValue() === 'Unsent fictional field draft', `${name}: unsent form draft preserved`);
          check(await page.getByLabel(FIELD.label).isDisabled(), `${name}: form composer blocked`);
          check(await page.getByRole('button', { name: 'Send', exact: true }).isDisabled(), `${name}: form submit blocked`);
          check(await page.getByRole('button', { name: 'Change answer: fictional@example.invalid', exact: true }).isDisabled(), `${name}: earlier-answer edit blocked`);
        }
        check(await page.getByText('fictional@example.invalid', { exact: true }).first().isVisible(), `${name}: completed answer remains visible`);
        check(await page.getByRole('button', { name: 'Talk to a person', exact: true }).isDisabled(), `${name}: handover write blocked`);
        check(await page.getByRole('button', { name: 'Mock documentation example', exact: true }).isDisabled(), `${name}: related-choice write blocked`);
      } else {
        check(await page.getByRole('button', { name: 'Mock documentation example', exact: true }).isDisabled(), `${name}: example-choice write blocked`);
        check(await page.locator('.support-ended').count() === 0, `${name}: failure did not end conversation`);
      }
      const pauseIndex = requests.length;
      const checked = page.waitForResponse(response => new URL(response.url()).pathname === '/api/conversation/recover');
      await page.getByRole('button', { name: 'Check session status', exact: true }).click();
      await checked;
      if (['paused', 'edit'].includes(mode)) {
        await page.waitForFunction(() => [...document.querySelectorAll('button')].some(button =>
          button.textContent.trim() === 'Check session status' && !button.disabled));
        check(await input.isDisabled(), `${name}: uncertain recovery stays paused`);
        await page.getByRole('button', { name: 'Check session status', exact: true }).click();
      }
      await page.getByText('Recovered accepted answer.', { exact: true }).waitFor();
      check(await input.isEnabled(), `${name}: verified recovery resumes composer`);
      const recoveryRequests = requests.slice(pauseIndex);
      check(recoveryRequests.every(r => r.path === '/api/conversation/recover'), `${name}: recovery sent no DCR/application write endpoint`);
      check(requests.slice(before).filter(r => r.path === (panel ? '/application/ask' : '/chat')).length === 1,
        `${name}: accepted request not resubmitted`);
      if (panel) {
        if (mode === 'edit') {
          check(await page.locator('.ap-edit-box input').inputValue() === 'edited-fictional@example.invalid', `${name}: recovered edit draft preserved`);
          await page.getByRole('button', { name: 'Keep this answer', exact: true }).click();
        }
        check(await page.getByLabel(FIELD.label).inputValue() === 'Unsent fictional field draft', `${name}: recovered state preserves draft`);
      }
      check(errors.length === 0, `${name}: no browser exceptions`);
      await page.screenshot({ path: path.join(OUT, `${panel ? 'help' : 'faq'}-${mode}-recovered.png`) });

      // Pause again and verify restart is explicit and usable rather than a hidden reset.
      await input.fill('lost'); await input.press('Enter');
      await page.getByRole('button', { name: 'Check session status', exact: true }).waitFor();
      if (panel) {
        page.once('dialog', dialog => dialog.accept());
        await page.getByRole('button', { name: 'Start a new demo', exact: true }).click();
        await page.getByRole('button', { name: 'Start the application', exact: true }).waitFor();
        check(await page.getByText('fictional@example.invalid', { exact: true }).count() === 0, `${name}: explicit restart clears old application screen`);
        await page.getByRole('button', { name: 'Start the application', exact: true }).click();
        await page.getByLabel(EMAIL.field.label).waitFor();
      } else {
        await page.getByRole('button', { name: 'Start a new chat', exact: true }).last().click();
        await page.getByText('Fictional welcome.', { exact: true }).waitFor();
        check(await page.getByText('Recovered accepted answer.', { exact: true }).count() === 0, `${name}: explicit restart clears old chat`);
      }
      check(await input.isEnabled(), `${name}: restarted session usable`);
      await page.close();
    }
  }
  fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify({ kind: 'mock_browser_fault_integration',
    synthetic: true, live_dcr_or_model_evaluation: false, checks, requests }, null, 2));
  console.log(`Passed ${checks.length} mock browser reliability checks. Artifacts: ${OUT}`);
} catch (error) {
  fs.writeFileSync(path.join(OUT, 'failure.json'), JSON.stringify({ kind: 'mock_browser_fault_integration',
    synthetic: true, failure: error.message, checks, requests }, null, 2));
  throw error;
} finally {
  await browser.close();
  for (const socket of sockets) socket.destroy();
  await new Promise(resolve => server.close(resolve));
}
