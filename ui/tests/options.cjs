// Exercise the browser against an isolated synthetic provider.
const assert = require('node:assert/strict');
const {spawn, execFileSync} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {chromium} = require('playwright-core');

async function run() {
  const browser = await chromium.launch({channel: 'chrome'});
  const workspace = mkdtempSync(join(tmpdir(), 'drift-options-test-'));
  const server = spawn(process.env.PYTHON || 'python',
    ['ui/app.py', '--fixture', '--workspace-root', workspace, '--port', '0'],
    {stdio: ['ignore', 'pipe', 'inherit']});
  try {
    const [line] = await once(server.stdout, 'data');
    const page = await browser.newPage({viewport: {width: 1100, height: 800}});
    page.setDefaultTimeout(20000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const field = id => page.locator('#' + id);
    await page.goto(line.toString().trim().split(' ').pop());
    await field('key').fill('demo-connect');
    await field('key').press('Enter');
    await field('from').waitFor();
    const controls = await page.locator('#theme, #download-basis, #asset-type, #from').evaluateAll(elements =>
      elements.map(element => {
        const style = getComputedStyle(element);
        return [style.fontFamily, style.fontSize, element.getBoundingClientRect().height];
      }));
    assert.deepEqual(controls[0], controls[1]);
    assert.deepEqual(controls[1], controls[2]);
    assert.deepEqual(controls[2], controls[3]);
    await field('asset-type').selectOption('options');
    await field('opt-symbol').fill('XLE');
    await field('opt-from').fill('2025-12-02');
    await field('opt-to').fill('2025-12-03');
    assert.equal(await field('opt-filters').isVisible(), false);
    let searches = 0;
    await page.route('**/options/discover', async route => {
      searches++;
      if (searches === 1) await field('opt-stop').click();
      await route.continue();
    });
    await field('opt-find').press('Enter');
    await field('opt-status').getByText(/Stopped/).waitFor();
    assert.equal(await field('opt-filters').isVisible(), false);
    await field('opt-find').press('Enter');
    await field('opt-expiry').selectOption('2025-12-19');
    assert.match(await field('opt-expiry').innerText(), /2026-01-16 .1.2 sessions/);
    assert.equal(await field('opt-download').isVisible(), false);
    assert.equal(await page.evaluate(() =>
      document.querySelector('#opt-counts').getBoundingClientRect().bottom <
      document.querySelector('#opt-preview').getBoundingClientRect().top), true);
    await field('opt-second').selectOption('2025-12-05');
    await field('opt-low').selectOption('90');
    await field('opt-high').selectOption('90');
    await field('opt-preview').press('Enter');
    await page.locator('#opt-download:visible, #opt-error:not(:empty)').first().waitFor();
    assert.equal(await field('opt-error').textContent(), '');
    assert.equal(searches, 2);
    assert.match(await field('opt-estimate').innerText(), /Contracts\s+4\s+Daily requests\s+8/);
    await field('opt-download').press('Enter');
    await field('opt-pause').click();
    await field('opt-resume').click();
    await field('opt-open').waitFor({timeout: 60000});
    await field('connection-panel').locator('summary').click();
    await field('disconnect').click();
    await field('auth').waitFor();
    await page.locator('nav a[href="#saved"]').click();
    await field('opt-saved').locator('a').waitFor();
    const health = field('opt-saved').getByRole('button',{name:/Health for/});
    const id = (await field('opt-saved').locator('a').getAttribute('href')).split('/').pop();
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/options/health')), health.press('Enter')]);
    const report = await response.json();
    const cli = JSON.parse(execFileSync(process.env.PYTHON || 'python',
      ['-m','drift_data','options-health','--workspace',join(workspace,'fixture-options'),'--id',id]));
    assert.deepEqual(report, cli);
    await page.waitForSelector('#health-body button');
    assert.match(await field('health-counts').textContent(), /Successful requests 8\/8 .*Prices 6\/8/);
    await page.selectOption('#health-filters [name=outcome]', 'empty');
    assert.equal(await page.locator('#health-body tr').count(),2);
    const selected = page.locator('#health-body button').first();
    await selected.press('Enter');
    assert.match(await field('health-reason').textContent(), /no bar/);
    await page.keyboard.press('Escape');
    assert(await selected.evaluate(el => el === document.activeElement));
    await field('health-close').click();
    await field('opt-saved').locator('a').press('Enter');
    await page.locator('#opt-explorer:visible, #opt-library-error:not(:empty)').first().waitFor({timeout: 4000}).catch(async () => {
      throw Error(JSON.stringify([page.url(),errors,await field('page-saved').innerText()]));
    });
    assert.equal(await field('opt-library-error').textContent(), '');
    assert.match(await field('opt-coverage').innerText(), /All 8 price requests finished.*6 daily price bars returned, 2 with no bar/);
    assert.match(await field('opt-no-bar-note').innerText(), /no trades qualify/);
    await field('opt-session').selectOption('2025-12-03');
    await field('opt-term').selectOption('2025-12-19');
    await field('opt-strikes').getByText('No bar').press('Enter');
    assert.equal(await field('opt-contract-no-bar').isVisible(), true);
    assert.match(await field('opt-history').innerText(), /no bar returned/);
    assert.equal(await field('opt-chart').isVisible(), true);
    const [download] = await Promise.all([page.waitForEvent('download'), field('opt-export').press('Enter')]);
    assert.match(download.suggestedFilename(), /^drift-options-[a-f0-9]{32}\.zip$/);
    const moved = join(workspace, 'moved.zip');
    await download.saveAs(moved);
    const verified = JSON.parse(execFileSync(process.env.PYTHON || 'python',
      ['-m', 'drift_data', 'options-verify', '--bundle', moved]));
    assert.equal(verified.rows.option_coverage, 8);
    assert.equal(verified.rows.option_daily_bars, 6);
    await page.reload();
    await field('opt-explorer').waitFor();
    await page.setViewportSize({width: 360, height: 800});
    await field('opt-strikes').locator('button').first().press('Enter');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 360);
    await field('opt-underlying').click();
    assert.equal(await field('library-filter').inputValue(), 'XLE');
    await page.locator('nav a[href="#new"]').click();
    await field('key').fill('demo-connect');
    await field('key').press('Enter');
    await field('asset-type').selectOption('options');
    await field('opt-symbol').fill('aapl');
    await field('opt-from').fill('2025-12-03');
    await field('opt-to').fill('2025-12-03');
    await field('opt-find').press('Enter');
    await field('opt-expiry').selectOption('2025-12-19');
    await field('opt-right').selectOption('put');
    await field('opt-low').selectOption('115');
    await field('opt-high').selectOption('105');
    assert.equal(await field('opt-preview').isDisabled(), true);
    assert.match(await field('opt-filter-error').innerText(), /Minimum strike exceeds/);
    await field('opt-low').selectOption('110');
    await field('opt-high').selectOption('110');
    assert.match(await field('opt-summary').innerText(), /Estimated price requests\s+1/);
    await field('opt-preview').click();
    await field('opt-download').waitFor();
    assert.equal(await field('opt-error').textContent(), '');
    assert.match(await field('opt-selection').textContent(), /O:AAPL/);
    await field('opt-download').click();
    await field('opt-open').waitFor();
    await field('opt-open').click();
    await field('opt-export').waitFor();
    assert.equal(await field('opt-coverage').innerText(), 'The price request finished. No daily price bars were returned.');
    assert.equal(await field('opt-no-bar-note').isVisible(), true);
    await field('opt-strikes').getByRole('button', {name: /No bar/}).click();
    assert.equal(await field('opt-chart').isVisible(), false);
    assert.equal(await field('opt-contract-no-bar').isVisible(), true);
    const [aaplDownload] = await Promise.all([page.waitForEvent('download'), field('opt-export').click()]);
    const aaplMoved = join(workspace, 'aapl.zip');
    await aaplDownload.saveAs(aaplMoved);
    const aaplVerified = JSON.parse(execFileSync(process.env.PYTHON || 'python',
      ['-m', 'drift_data', 'options-verify', '--bundle', aaplMoved]));
    assert.equal(aaplVerified.rows.option_daily_bars, 0);
    await page.locator('nav a[href="#new"]').click();
    await field('opt-symbol').fill('NVDA');
    assert.equal(await field('opt-expiry').isDisabled(), true);
    assert.equal(await field('opt-preview').isDisabled(), true);
    assert.equal(await field('opt-filters').isVisible(), false);
    assert.deepEqual(errors, []);
  } finally {
    server.kill();
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
