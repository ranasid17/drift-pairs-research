// Simulate lost browser responses while the actual fixture worker keeps running.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {chromium} = require('playwright-core');

async function run() {
  const browser = await chromium.launch({channel: 'chrome'});
  const server = spawn(process.env.PYTHON || 'python', ['ui/app.py', '--workspace-root',
    mkdtempSync(join(tmpdir(), 'drift-status-')), '--fixture', '--fixture-slow', '--port', '0'],
    {stdio: ['ignore', 'pipe', 'inherit']});
  try {
    const [output] = await Promise.race([once(server.stdout, 'data'),
      once(server, 'exit').then(() => { throw Error('Service failed to start'); })]);
    const url = output.toString().trim().split(' ').pop();
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error));
    const state = name => page.getByRole('heading', {name, exact: true}).waitFor();
    const shot = async name => {
      if (process.env.SCREENSHOTS) await page.locator('#activity').screenshot({
        path: join(process.env.SCREENSHOTS, name + '.png')
      });
    };
    let submissions = 0, failures = 1, polls = 0;
    const ids = new Set();
    await page.route(/\/jobs\/[a-f0-9]{32}$/, async route => {
      polls++;
      ids.add(route.request().url());
      if (failures > 0) {
        failures--;
        return route.fulfill({status: 503, json: {error: {code: 'WORKER_UNAVAILABLE'}}});
      }
      return route.continue();
    });
    await page.route('**/api/v1/jobs', async route => {
      if (route.request().method() === 'POST' && ++submissions === 3) {
        const response = await route.fetch();
        assert.equal(response.status(), 202);
        return route.abort();
      }
      return route.continue();
    });
    await page.goto(url);
    await page.fill('#key', 'demo-connect');
    await page.click('#submit-key');
    async function start(ticker, end) {
      await page.fill('#symbol-input', ticker);
      await page.fill('#from', '2025-01-02');
      await page.fill('#to', end);
      await page.click('#preview');
      await page.click('#download');
    }
    await start('NVDA', '2025-01-31');
    await state('Reconnecting to download');
    assert(await page.isDisabled('#download'));
    await shot('status-reconnecting');
    await state('Download saved');
    assert.equal(ids.size, 1);
    assert.equal(submissions, 1);

    await start('SPY', '2025-01-31');
    await state('Waiting for the provider');
    await page.route('**/cancel', async route => {
      const response = await route.fetch();
      assert.equal(response.status(), 202);
      await route.abort();
    });
    await page.click('#cancel');
    await state('Download cancelled');
    assert.equal(await page.locator('#download-result').isVisible(), false);

    // Single-day submission finishes before the browser can reconnect.
    await start('AAPL', '2025-01-02');
    await state('Reconnecting to download');
    await page.reload();
    await state('Download saved');
    assert.match(await page.innerText('#download-ticker'), /AAPL/);
    assert.equal(submissions, 3);

    polls = 0;
    failures = 5;
    await start('NVDA', '2025-01-03');
    await state('Status unavailable');
    assert.equal(polls, 5);
    assert(await page.isDisabled('#download'));
    await shot('status-manual');
    await page.click('#check-status');
    await state('Download saved');
    assert.equal(submissions, 4);
    assert.equal((await (await page.request.get(url + '/api/v1/datasets')).json()).items.length, 3);
    assert.deepEqual(errors, []);
    console.log('PASS: transient outage, lost cancellation, lost submission with reload, bounded retries and manual check');
  } finally {
    server.kill('SIGINT');
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
