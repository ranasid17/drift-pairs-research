// Exercise the real catalog API with delayed browser responses.
const assert = require('node:assert/strict');
const {spawn, execFileSync} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {chromium} = require('playwright-core');

async function run() {
  const python = process.env.PYTHON || 'python';
  const workspace = mkdtempSync(join(tmpdir(), 'drift-catalog-'));
  const browser = await chromium.launch({channel: 'chrome'});
  const server = spawn(python, ['ui/app.py', '--workspace-root', workspace, '--fixture', '--port', '0'],
    {stdio: ['ignore', 'pipe', 'inherit']});
  try {
    const [line] = await Promise.race([once(server.stdout, 'data'),
      once(server, 'exit').then(() => { throw Error('Service exited during startup'); })]);
    const url = line.toString().trim().split(' ').pop();
    const page = await browser.newPage({viewport:{width:1100, height:740}});
    const errors = [];
    page.on('pageerror', error => errors.push(error));
    const list = page.locator('#library-list');
    const field = page.locator('#library-filter');
    const more = page.locator('#library-more');
    const status = text => page.locator('#library-status').getByText(text, {exact:true}).waitFor();
    const shot = async name => {
      if (process.env.SCREENSHOTS) await page.screenshot({path:join(process.env.SCREENSHOTS, name)});
    };
    const search = async text => {
      await field.fill(text);
      await field.press('Enter');
    };
    await page.goto(url + '/#saved');
    await status('No saved downloads yet.');
    const fixture = JSON.parse(execFileSync(python, ['-m','ui.tests.catalog_fixture',workspace],
      {env:{...process.env, PYTHONPATH:'.:ui/tests'}}));
    await page.reload();
    await status('50 datasets shown.');
    const items = list.locator('tr');
    assert.deepEqual(await page.locator('#library-table th').allTextContents(),
      ['Ticker','Requested','Rows','Coverage','Acquired']);
    const expected = fixture.sorted.map(entry => entry.id === fixture.unavailable ? 'Unavailable dataset' : entry.end);
    async function visibleDates() {
      return items.evaluateAll(nodes => nodes.map(node =>
        node.textContent.match(/ to (\d{4}-\d{2}-\d{2})/)?.[1] || 'Unavailable dataset'));
    }
    assert.deepEqual(await visibleDates(), expected.slice(0,50));
    await shot('catalog-newest.png');
    await more.click();
    await status('57 datasets shown.');
    assert.deepEqual(await visibleDates(), expected);
    assert.equal(await more.isVisible(), false);

    const pending = [];
    let pause = 'search';
    await page.route(/\/api\/v1\/datasets\?/, async route => {
      const query = new URL(route.request().url()).searchParams;
      if ((pause === 'search' && query.get('ticker') === 'AAPL') || (pause === 'more' && query.has('cursor'))) {
        const response = await route.fetch();
        await new Promise(resolve => pending.push(async () => {
          await route.fulfill({response});
          resolve();
        }));
      } else if (pause === 'error' && query.get('ticker') === 'BAD') {
        await route.fulfill({status:503,json:{error:{message:'Unavailable'}}});
      } else {
        await route.continue();
      }
    });
    const waitForHeld = async () => {
      for (let i = 0; i < 100 && !pending.length; i++) await new Promise(resolve => setTimeout(resolve, 30));
      assert.equal(pending.length, 1);
    };
    async function releaseAndVerify() {
      const oldResponse = page.waitForResponse(response => {
        const query = new URL(response.url()).searchParams;
        return query.get('ticker') === 'AAPL' || query.has('cursor');
      });
      await pending.shift()();
      await (await oldResponse).finished();
      // Wait for the browser to render after processing the response body.
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      assert.deepEqual(await visibleDates(), expected.slice(-2));
      assert.equal(await more.isVisible(), false);
    }
    await search('AAPL');
    await status('Loading saved downloads…');
    await waitForHeld();
    await search(' brk. ');
    await status('2 datasets shown.');
    await releaseAndVerify();

    await page.getByRole('button', {name:'Clear', exact:true}).click();
    await status('50 datasets shown.');
    assert.equal(await field.inputValue(), '');
    pause = 'more';
    await more.click();
    await status('Loading more datasets…');
    await waitForHeld();
    await search('BRK.B');
    await status('2 datasets shown.');
    await releaseAndVerify();

    await page.setViewportSize({width:375,height:760});
    await page.selectOption('#theme','dark');
    assert(await page.locator('body').evaluate(el => el.scrollWidth <= innerWidth));
    await shot('catalog-filter-mobile.png');
    await list.getByRole('button', {name:/BRK.B/}).first().click();
    await page.getByRole('heading', {name:/BRK.B.*Unadjusted/}).waitFor();
    await page.reload();
    await page.getByRole('heading', {name:/BRK.B.*Unadjusted/}).waitFor();
    assert.equal(await page.locator('#fixture').isVisible(), true);
    assert.equal(await page.locator('#state').textContent(), 'Disconnected');

    pause = 'error';
    await search('BAD');
    await status('Could not search saved data. Check the ticker and local service, then try again.');
    await search('ZZZZ');
    await status('No saved datasets match “ZZZZ”.');
    assert.equal(await items.count(), 0);
    assert.deepEqual(errors, []);
    console.log('PASS: ordered 57 datasets, filtered across pages, suppressed stale search and pagination, reopened without a key.');
  } finally {
    server.kill('SIGINT');
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
