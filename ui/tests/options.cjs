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
    await field('asset-type').selectOption('options');
    await field('opt-symbol').selectOption('XLE');
    await field('opt-from').fill('2025-12-02');
    await field('opt-to').fill('2025-12-03');
    await field('opt-expiry').fill('2025-12-19');
    await field('opt-second').fill('2025-12-05');
    await field('opt-low').fill('90');
    await field('opt-high').fill('90');
    await field('opt-preview').press('Enter');
    await page.locator('#opt-download:visible, #opt-error:not(:empty)').first().waitFor();
    assert.equal(await field('opt-error').textContent(), '');
    assert.match(await field('opt-estimate').innerText(), /4 contracts · 8 daily requests/);
    await field('opt-download').press('Enter');
    await field('opt-pause').click();
    await field('opt-resume').click();
    await field('opt-open').waitFor({timeout: 60000});
    await field('connection-panel').locator('summary').click();
    await field('disconnect').click();
    await field('auth').waitFor();
    await page.locator('nav a[href="#saved"]').click();
    await field('opt-saved').locator('a').waitFor();
    await field('opt-saved').locator('a').press('Enter');
    await page.locator('#opt-explorer:visible, #opt-library-error:not(:empty)').first().waitFor({timeout: 4000}).catch(async () => {
      throw Error(JSON.stringify([page.url(),errors,await field('page-saved').innerText()]));
    });
    assert.equal(await field('opt-library-error').textContent(), '');
    await field('opt-session').selectOption('2025-12-03');
    await field('opt-term').selectOption('2025-12-19');
    await field('opt-strikes').getByText('No bar').press('Enter');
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
    assert.deepEqual(errors, []);
  } finally {
    server.kill();
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
