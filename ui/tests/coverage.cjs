// Run from the repository root with Chrome and playwright-core.
const assert = require('node:assert/strict');
const {execFileSync, spawn} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {chromium} = require('playwright-core');

async function run() {
  const python = process.env.PYTHON || 'python';
  const workspace = mkdtempSync(join(tmpdir(), 'drift-coverage-'));
  execFileSync(python, ['-m', 'ui.tests.download_demo', '--workspace', workspace],
    {env: {...process.env, PYTHONPATH: '.:ui/tests'}});
  const browser = await chromium.launch({channel: 'chrome'});
  const server = spawn(python, ['ui/app.py', '--workspace-root', workspace, '--fixture', '--port', '0'],
    {stdio: ['ignore', 'pipe', 'inherit']});
  try {
    const [output] = await Promise.race([once(server.stdout, 'data'),
      once(server, 'exit').then(() => { throw Error('Service exited before startup'); })]);
    const url = output.toString().trim().split(' ').pop();
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/);
    const page = await browser.newPage({viewport: {width: 1060, height: 940}});
    const errors = [];
    page.on('pageerror', error => errors.push(error));
    const shot = async (locator, name) => {
      if (process.env.SCREENSHOTS) await locator.screenshot({path: join(process.env.SCREENSHOTS, name)});
    };
    const connect = async () => {
      await page.fill('#key', 'demo-connect');
      await page.click('#submit-key');
      await page.waitForSelector('#builder');
    };
    const download = async (start, end) => {
      await page.fill('#symbol-input', 'AMD');
      await page.fill('#from', start);
      await page.fill('#to', end);
      await page.click('#preview');
      await page.click('#download');
      await page.getByRole('heading', {name: 'Download saved'}).waitFor();
    };

    // Capture the old client rendering against the same synthetic backend.
    if (process.env.BEFORE_REF) {
      for (const [path, file] of [['/', 'index.html'], ['/connection.js', 'connection.js']]) {
        const body = execFileSync('git', ['show', process.env.BEFORE_REF + ':ui/' + file]);
        await page.route(url + path, route => route.fulfill({
          body, contentType: file.endsWith('.html') ? 'text/html; charset=utf-8' : 'text/javascript',
        }));
      }
      await page.goto(url);
      await connect();
      await download('2024-01-04', '2026-12-18');
      assert.match(await page.innerText('#download-status'), /Missing sessions: 2024-01-04,/);
      await shot(page.locator('#activity'), 'coverage-before.png');
      await page.unrouteAll();
    }

    await page.goto(url);
    if (!process.env.BEFORE_REF) await connect();
    assert(await page.locator('#builder').evaluate(el => el.nextElementSibling.id === 'activity'));
    const panel = page.locator('#download-coverage');
    await download('2024-01-04', '2026-12-18');
    assert.match(await panel.innerText(), /501 of 743 sessions available/);
    const segments = panel.locator('.coverage-timeline span');
    assert.deepEqual(await segments.evaluateAll(nodes => nodes.map(node => node.className)),
      ['coverage-missing', 'coverage-available', 'coverage-missing']);
    assert.match(await panel.locator('.coverage-ranges li').nth(0).innerText(),
      /2024-01-04 through 2024-12-17 · 241 sessions/);
    assert.match(await panel.locator('.coverage-ranges li').nth(1).innerText(), /2026-12-18 · 1 session/);
    assert.equal(await panel.locator('.coverage-dates').isVisible(), false);
    await panel.getByText('Exact missing dates (242)').click();
    assert.equal(await panel.locator('.coverage-dates li:visible').count(), 242);
    await panel.getByText('Exact missing dates (242)').click();
    await shot(page.locator('#activity'), 'coverage-after.png');
    const historyLink = panel.getByRole('link', {name: /Massive history windows/});
    const href = await historyLink.getAttribute('href');
    await page.context().route(href, route => route.fulfill({body: 'Provider documentation fixture'}));
    const popup = page.waitForEvent('popup');
    await historyLink.click();
    const guide = await popup;
    await guide.waitForURL(href);
    assert.equal(page.url(), url + '/');
    await guide.close();

    await page.click('#disconnect');
    await page.getByRole('button', {name: /AMD.*501 rows/}).click();
    const saved = page.locator('#dataset-coverage');
    await saved.getByText('501 of 743 sessions available').waitFor();
    assert.equal(await saved.innerText(), await panel.innerText());
    await page.locator('#dataset-rows tr').last().waitFor();
    assert.equal(await page.locator('#dataset-rows tr').count(), 501);
    assert.equal(await page.locator('#dataset-chart circle').count(), 501);
    const table = page.locator('#dataset-table');
    assert(await table.evaluate(el => {
      el.scrollTop = el.scrollHeight;
      return el.scrollTop > 0;
    }));
    assert.equal(await table.locator('tbody tr').last().locator('td').first().innerText(), '2026-12-17');
    assert.equal(await page.locator('#dataset-next, #dataset-prev').count(), 0);
    await table.evaluate(el => { el.scrollTop = 0; });
    await shot(page.locator('#dataset-view'), 'saved-full-history.png');
    await page.setViewportSize({width: 375, height: 812});
    await page.selectOption('#theme', 'dark');
    assert(await saved.evaluate(el => el.scrollWidth <= el.clientWidth));
    await shot(saved, 'coverage-narrow.png');
    const downloadFile = page.waitForEvent('download');
    await page.click('#dataset-export');
    assert.equal(await (await downloadFile).failure(), null);

    await page.getByRole('button', {name: /AAPL.*5 rows/}).click();
    await saved.getByText('Within available history').waitFor();
    assert.match(await saved.innerText(), /2025-01-08 · 1 session/);
    await connect();
    await download('2025-01-04', '2025-01-05');
    assert.match(await panel.innerText(), /No trading sessions were scheduled/);
    await download('2024-01-04', '2024-01-05');
    assert.match(await panel.innerText(), /0 of 2 sessions available/);
    assert.match(await panel.innerText(), /provider returned no bars/);
    await download('2025-01-13', '2025-01-17');
    assert.match(await panel.innerText(), /5 of 5 sessions available/);
    assert.equal(await panel.locator('.coverage-missing').count(), 0);
    assert.deepEqual(errors, []);
    console.log('Coverage passed for AMD, both empty states, full coverage and the interior gap.');
  } finally {
    server.kill('SIGINT');
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
