// Optional offline browser scenario. Run from the repository root with Chrome and playwright-core.
const assert = require('node:assert/strict');
const {spawn, execFileSync} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {chromium} = require('playwright-core');

const python = process.env.PYTHON || 'python';
const workspace = mkdtempSync(join(tmpdir(), 'drift-u10-'));
let server, url;

async function start() {
  const port = url ? new URL(url).port : '0';
  server = spawn(python, ['ui/app.py', '--workspace-root', workspace, '--port', port,
    '--fixture', '--fixture-slow'], {stdio: ['ignore', 'pipe', 'inherit']});
  const [output] = await Promise.race([once(server.stdout, 'data'),
    once(server, 'exit').then(() => { throw Error('Service exited before startup'); })]);
  url = output.toString().trim().split(' ').pop();
  assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/);
}

async function stop(signal = 'SIGINT') {
  if (!server || server.exitCode !== null || server.signalCode) return;
  const exited = once(server, 'exit');
  server.kill(signal);
  await exited;
}

async function run() {
  const browser = await chromium.launch({channel: 'chrome'});
  const errors = [];
  try {
    await start();
    const page = await browser.newPage({viewport: {width: 1080, height: 860}});
    page.on('pageerror', error => errors.push(error));
    page.setDefaultTimeout(15000);
    const state = title => page.getByRole('heading', {name: title, exact: true}).waitFor();
    async function shot(name) {
      if (process.env.SCREENSHOTS) {
        await page.screenshot({path: join(process.env.SCREENSHOTS, 'u10-' + name + '.png')});
      }
    }
    async function connect() {
      await page.fill('#key', 'demo-connect');
      await page.click('#submit-key');
      await page.waitForSelector('#builder');
    }
    async function download(ticker) {
      await page.fill('#symbol-input', ticker);
      await page.fill('#from', '2025-01-02');
      await page.fill('#to', '2025-01-31');
      await page.click('#preview');
      await page.click('#download');
      await page.locator('#download-status').filter({hasText: '1 page received'}).waitFor();
    }
    const pending = async () => (await (await page.request.get(url + '/api/v1/jobs')).json()).items;
    await page.goto(url);
    await connect();
    await download('SPY');
    await state('Waiting for the provider');
    await page.reload();
    await state('Waiting for the provider');
    const search = page.waitForResponse(response => response.url().includes('/api/v1/datasets?'));
    await page.getByRole('link', {name: 'Saved data', exact: true}).click();
    await page.click('#library-search');
    assert.equal((await search).status(), 200);
    await page.getByRole('link', {name: 'New download', exact: true}).click();
    await state('Waiting for the provider');
    await page.click('#cancel');
    await state('Download cancelled');
    await download('NVDA');
    await page.reload();
    await state('Downloading');
    await page.click('#cancel');
    await state('Cancellation pending');
    await shot('pending');
    await state('Download cancelled');
    await download('NVDA');
    await page.locator('#connection-panel summary').click();
    await page.click('#disconnect');
    await state('Download cancelled');
    assert.deepEqual(await pending(), []);
    console.log('Rate wait, reload, in-flight cancellation and disconnect passed');
    await connect();
    await download('NVDA');
    const [original] = await pending();
    await stop('SIGKILL');
    await start();
    await page.goto(url);
    await state('Interrupted downloads');
    assert.equal((await pending())[0].job_id, original.job_id);
    await shot('interrupted');
    await page.click('#interrupted button');
    assert(await page.locator('#key').evaluate(el => el === document.activeElement));
    await connect();
    await page.fill('#symbol-input', 'SPY');
    assert.equal((await pending())[0].state, 'interrupted');
    await shot('resume');
    await page.getByRole('button', {name: 'Resume', exact: true}).click();
    await state('Downloading');
    assert.equal((await pending())[0].job_id, original.job_id);
    await state('Download saved');
    assert.match(await page.innerText('#active-request'), /NVDA/);
    assert.match(await page.innerText('#download-status'), /20 saved rows/);
    assert.deepEqual(await pending(), []);
    execFileSync(python, ['-c', `
import sqlite3, sys
from pathlib import Path
import pyarrow.parquet as pq
root = Path(sys.argv[1]) / 'downloads/v1'
with sqlite3.connect(root / 'jobs/jobs.sqlite3') as db:
    assert db.execute("select count(*) from jobs where state='cancelled' and dataset is null").fetchone() == (3,)
    dataset, attempts = db.execute("select dataset,attempts from jobs where id=? and state='completed'", (sys.argv[2],)).fetchone()
    assert attempts == 4, attempts  # reference, first page, interrupted second page, retried second page
with sqlite3.connect(root / 'catalog.sqlite3') as db:
    assert db.execute('select id from datasets').fetchall() == [(dataset,)]
days = pq.read_table(root / 'datasets' / dataset / 'bars.parquet')['session_date'].to_pylist()
assert len(days) == len(set(days)) == 20 and days == sorted(days)
`, workspace, original.job_id], {stdio: 'inherit'});
    console.log('Process kill and explicit resume passed. One publication, 20 unique dates, four attempts.');
    await download('NVDA');
    await stop();
    await start();
    await page.goto(url);
    await state('Interrupted downloads');
    await connect();
    execFileSync(python, ['-c', `
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("update pages set checkpoint=? where job in (select id from jobs where state='interrupted')", (b'{}',))
`, join(workspace, 'downloads/v1/jobs/jobs.sqlite3')]);
    await page.click('#interrupted button');
    await page.getByRole('button', {name: 'New request'}).waitFor();
    assert.equal((await pending())[0].state, 'interrupted');
    await page.getByRole('link', {name: 'Saved data', exact: true}).click();
    await page.getByRole('button', {name: /NVDA.*20 rows/}).click();
    await page.waitForSelector('#dataset-rows tr');
    assert.deepEqual(errors, []);
    console.log('Orderly shutdown, corrupt checkpoint refusal and prior dataset readback passed');
  } finally {
    await stop();
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
