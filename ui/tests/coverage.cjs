// Run from the repository root with Chrome and playwright-core.
const assert = require('node:assert/strict');
const {execFileSync, spawn} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync, readFileSync} = require('node:fs');
const {createHash} = require('node:crypto');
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
    const page = await browser.newPage({viewport: {width: 1060, height: 940}, hasTouch: true});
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
    assert.equal(await page.locator('#download-rows').innerText(), '501');
    assert.equal(await page.locator('#download-ticker').innerText(), 'AMD');
    const gaps = panel.getByRole('table', {name:'Missing session ranges'});
    assert.match(await gaps.getByRole('row').nth(1).innerText(), /2024-01-04 to 2024-12-17/);
    assert.equal(await gaps.getByRole('row').nth(1).getByRole('cell').last().innerText(), '241');
    assert.match(await gaps.getByRole('row').nth(2).innerText(), /2026-12-18/);
    const exact = panel.locator('.coverage-dates');
    assert.equal(await exact.isVisible(), false);
    await panel.getByText('Exact missing dates (242)').click();
    const ranges = await exact.locator('tbody tr').evaluateAll(rows => rows.map(row => ({
      dates: [...row.querySelectorAll('time')].map(date => date.dateTime),
      count: Number(row.lastElementChild.textContent)
    })));
    assert(ranges.length < 242);
    const expanded = ranges.flatMap(({dates,count}) => {
      const first = Date.parse(dates[0]), last = Date.parse(dates.at(-1));
      assert.equal((last - first) / 86400000 + 1, count);
      return Array.from({length:count}, (_, i) => new Date(first + i * 86400000).toISOString().slice(0,10));
    });
    const metadataUrl = (await page.locator('#export-result').getAttribute('href')).replace(/\/parquet$/, '');
    const metadata = await (await page.request.get(url + metadataUrl)).json();
    assert.deepEqual(expanded, metadata.coverage.missing_sessions);
    await shot(panel, 'coverage-exact-table.png');
    await panel.getByText('Exact missing dates (242)').click();
    const historyLink = panel.getByRole('link', {name: /Massive history windows/});
    const href = await historyLink.getAttribute('href');
    await page.context().route(href, route => route.fulfill({body: 'Provider documentation fixture'}));
    const popup = page.waitForEvent('popup');
    await historyLink.click();
    const guide = await popup;
    await guide.waitForURL(href);
    assert.equal(page.url(), url + '/');
    await guide.close();

    const result = page.locator('#open-result');
    const firstResult = await result.getAttribute('href');
    const firstExport = await page.locator('#export-result').getAttribute('href');
    await page.getByRole('link', {name: 'Saved data', exact: true}).click();
    await page.fill('#library-filter', 'AAPL');
    const filtered = page.waitForResponse(response => response.url().includes('ticker=AAPL'));
    await page.click('#library-search');
    assert.equal((await filtered).status(), 200);
    await page.getByRole('link', {name: 'New download', exact: true}).click();
    await page.selectOption('#download-basis', 'split');
    await download('2026-01-04', '2026-12-18');
    assert.equal(await page.innerText('#result-basis'), 'Split-adjusted');
    const secondResult = await result.getAttribute('href');
    const secondExport = await page.locator('#export-result').getAttribute('href');
    assert.notEqual(secondResult, firstResult);
    async function verifyExport(path) {
      const response = await page.request.get(url + path);
      assert.equal(response.status(), 200);
      const metadata = await (await page.request.get(url + path.replace(/\/parquet$/, ''))).json();
      assert.equal(createHash('sha256').update(await response.body()).digest('hex'), metadata.parquet_hash);
    }
    await verifyExport(firstExport);
    await verifyExport(secondExport);
    const adjustedExport = await page.request.get(url + secondExport);
    assert.match(adjustedExport.headers()['content-disposition'], /-split-adjusted\.parquet/);
    await result.click();
    await page.locator('#dataset-page').getByText('241 saved rows').waitFor();
    assert.equal(await page.innerText('#dataset-basis'), 'Split-adjusted');
    assert.equal(await page.locator('#dataset-export').getAttribute('href'), secondExport);
    await page.getByRole('link', {name: 'New download', exact: true}).click();
    await page.selectOption('#download-basis', 'raw');
    await download('2024-01-04', '2026-12-18');
    assert.equal(await result.getAttribute('href'), firstResult);
    const completedCoverage = await panel.innerText();
    await page.evaluate(() => window.scrollTo(0, 0));
    if (process.env.SCREENSHOTS) await page.screenshot({path: join(process.env.SCREENSHOTS, 'p1-download-result.png'), fullPage:true});
    await page.locator('#connection-panel summary').click();
    await page.click('#disconnect');
    await result.click();
    const saved = page.locator('#dataset-coverage');
    await page.locator('#dataset-coverage-label').click();
    await saved.getByText('501 of 743 sessions available').waitFor();
    assert.deepEqual(await page.locator('#dataset-summary th').allTextContents(),
      ['Requested', 'Observed', 'Acquired', 'Price basis']);
    assert.equal(await page.locator('#dataset-requested').innerText(), 'From 2024-01-04 to 2026-12-18');
    assert.equal(await page.locator('#dataset-observed').innerText(), 'From 2024-12-18 to 2026-12-17');
    assert(await page.locator('#dataset-acquired time').getAttribute('datetime'));
    assert.equal(await saved.innerText(), completedCoverage);
    await page.locator('#dataset-coverage-label').click();
    await page.locator('#dataset-rows tr').last().waitFor();
    assert.equal(await page.locator('#dataset-rows tr').count(), 501);
    assert.equal(await page.locator('#dataset-chart circle').count(), 501);
    await page.selectOption('#chart-type', 'candles');
    assert.equal(await page.locator('#chart-description').innerText(), 'Daily candles');
    assert.equal(await page.locator('.candle-explanation:visible').count(), 3);
    const candles = page.locator('#dataset-chart .candle');
    assert.equal(await candles.count(), 501);
    assert.equal(await page.locator('#dataset-chart .volume').count(), 501);
    await page.click('#zoom-in');
    assert.equal(await candles.count(), 251);
    await page.click('#zoom-out');
    assert.equal(await candles.count(), 501);
    await page.fill('#chart-start', '2026-12-17');
    await page.getByRole('button', {name:'Apply dates'}).click();
    assert.equal(await candles.count(), 1);
    assert(await page.locator('#dataset-session').isDisabled());
    assert.equal(await page.locator('#dataset-rows tr').count(), 501);
    const csvFile = page.waitForEvent('download');
    await page.click('#dataset-csv');
    const csv = readFileSync(await (await csvFile).path(), 'utf8');
    assert.equal(csv.trim().split('\r\n').length, 502);
    await page.fill('#chart-end', '2026-12-16');
    await page.getByRole('button', {name:'Apply dates'}).click();
    assert.match(await page.innerText('#chart-error'), /ordered/);
    assert.equal(await candles.count(), 1);
    await page.click('#chart-reset');
    await page.selectOption('#chart-type', 'line');
    assert.equal(await page.locator('.candle-explanation:visible').count(), 0);
    assert.equal(await page.locator('#dataset-chart circle').count(), 501);
    const table = page.locator('#dataset-table');
    assert(await table.evaluate(el => {
      el.scrollTop = el.scrollHeight;
      return el.scrollTop > 0;
    }));
    assert.equal(await table.locator('tbody tr').last().locator('td').first().innerText(), '2026-12-17');
    assert.equal(await page.locator('#dataset-next, #dataset-prev').count(), 0);
    await table.evaluate(el => { el.scrollTop = 0; });
    await page.locator('#dataset-session').press('End');
    assert.match(await page.locator('#dataset-values').innerText(), /^2026-12-17/);
    assert.deepEqual(await page.locator('#dataset-readout th').allTextContents(),
      ['Date', 'Open', 'High', 'Low', 'Close', 'Volume']);
    assert.equal(await page.locator('#dataset-readout-row td').first().innerText(), '2026-12-17');
    assert.equal(await table.locator('.selected td').first().innerText(), '2026-12-17');
    await page.locator('#dataset-session').press('Home');
    assert.match(await page.locator('#dataset-values').innerText(), /^2024-12-18/);
    await table.getByRole('button', {name:'Close', exact:true}).click();
    assert.equal(await table.locator('th[aria-sort=ascending]').innerText(), 'Close ↑');
    const closes = (await table.locator('tbody td:nth-child(5)').allTextContents())
      .map(value => Number(value.replaceAll(',', '')));
    assert(closes.every((value, index) => index === 0 || closes[index - 1] <= value));
    const chartDate = await page.locator('#dataset-values').innerText();
    await table.getByRole('button', {name:'Close', exact:true}).click();
    assert.equal(await page.locator('#dataset-values').innerText(), chartDate);
    const lineage = page.locator('#dataset-lineage');
    await lineage.locator('xpath=ancestor::details').getByText('Data lineage').click();
    assert.deepEqual(await lineage.locator('th').allTextContents(),
      ['Source pages', 'Workspace file', 'Dataset ID', 'Parquet checksum', 'Timestamp convention']);
    assert.match(await lineage.innerText(), /SHA-256 fingerprint/);
    await shot(page.locator('#dataset-view'), 'saved-session-and-lineage.png');
    await shot(page.locator('#dataset-view'), 'p1-saved-light.png');
    await lineage.locator('xpath=ancestor::details').getByText('Data lineage').click();
    await page.setViewportSize({width: 375, height: 812});
    await page.emulateMedia({colorScheme:'dark'});
    await page.selectOption('#theme', 'system');
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
    await page.selectOption('#theme', 'dark');
    await page.locator('#dataset-coverage-label').click();
    await shot(page.locator('#dataset-view'), 'p1-saved-dark-mobile.png');
    assert(await saved.evaluate(el => el.scrollWidth <= el.clientWidth));
    const plot = page.locator('#dataset-chart');
    const bounds = await plot.boundingBox();
    await plot.scrollIntoViewIfNeeded();
    const visibleBounds = await plot.boundingBox();
    await page.touchscreen.tap(visibleBounds.x + bounds.width - 13, visibleBounds.y + 35);
    assert.match(await page.locator('#dataset-values').innerText(), /^2026-12-17/);
    const downloadFile = page.waitForEvent('download');
    await page.click('#dataset-export');
    assert.equal(await (await downloadFile).failure(), null);

    const aaplGroup = page.locator('.catalog-group').filter({
      has: page.locator('summary strong').getByText('AAPL',{exact:true}),
    });
    if (!await aaplGroup.evaluate(el => el.open)) await aaplGroup.locator('summary').click();
    await aaplGroup.getByRole('button',{name:/AAPL/}).click();
    await page.locator('#dataset-coverage-label').click();
    await saved.getByText('Within available history').waitFor();
    assert.match(await saved.innerText(), /2025-01-08/);
    await page.getByRole('link', {name: 'New download', exact: true}).click();
    await connect();
    await download('2025-01-04', '2025-01-05');
    assert.match(await panel.innerText(), /No trading sessions were scheduled/);
    await result.click();
    await page.locator('#dataset-page').getByText('No bars were returned.').waitFor();
    assert.equal(await page.locator('#dataset-chart').isVisible(), false);
    assert.equal(await page.locator('#dataset-observed').innerText(), 'No rows returned');
    assert.equal(await page.locator('#dataset-readout').isVisible(), false);
    await page.getByRole('link', {name: 'New download', exact: true}).click();
    await download('2024-01-04', '2024-01-05');
    assert.match(await panel.innerText(), /0 of 2 sessions available/);
    assert.match(await panel.innerText(), /provider returned no bars/);
    await download('2025-01-13', '2025-01-17');
    assert.match(await panel.innerText(), /5 of 5 sessions available/);
    assert.equal(await panel.locator('.coverage-missing').count(), 0);
    await download('2025-01-13', '2025-01-13');
    await result.click();
    await page.locator('#dataset-page').getByText('1 saved row').waitFor();
    assert.equal(await page.locator('#dataset-chart circle').count(), 1);
    assert(await page.locator('#dataset-session').isDisabled());
    await page.click('#dataset-update');
    assert(await page.isDisabled('#download-basis'));
    await page.fill('#to', '2025-01-15');
    await page.click('#preview');
    await page.getByText('Append new dates', {exact:false}).waitFor();
    await page.click('#download');
    await page.getByRole('heading', {name:'Download saved'}).waitFor();
    assert.equal(await page.innerText('#download-rows'), '3');
    await page.click('#exit-update');
    await page.fill('#symbol-input', 'aapl, XXX, NVDA, AAPL');
    await page.selectOption('#download-basis', 'split');
    await page.click('#preview');
    await page.click('#download');
    await page.getByRole('heading', {name:'Batch finished'}).waitFor();
    assert.equal(await page.locator('#batch-rows tr').count(), 3);
    assert.match(await page.innerText('#batch-rows'), /Ticker not found/);
    await page.getByRole('link', {name:'Open NVDA'}).click();
    await page.getByRole('heading', {name:/NVDA.*Split-adjusted/}).waitFor();
    await page.click('#dataset-update');
    await page.fill('#to', '2025-01-17');
    await page.click('#preview');
    await page.locator('#instrument').filter({hasText:'Full refresh'}).waitFor();
    await page.click('#download');
    await page.getByRole('heading', {name:'Download saved'}).waitFor();
    assert.equal(await page.innerText('#download-rows'), '5');
    assert.deepEqual(errors, []);
    console.log('Coverage passed for AMD, both empty states, full coverage and the interior gap.');
  } finally {
    server.kill('SIGINT');
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
