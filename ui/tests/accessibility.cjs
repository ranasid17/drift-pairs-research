// Run with Chrome, playwright-core and axe-core. Set BASELINE to report just the initial audit.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {chromium} = require('playwright-core');
const axe = require('axe-core');

async function run() {
  const baseline = Boolean(process.env.BASELINE);
  const workspace = mkdtempSync(join(tmpdir(), 'drift-accessibility-'));
  const browser = await chromium.launch({channel:'chrome'});
  async function serve() {
    const processHandle = spawn(process.env.PYTHON || 'python',
      ['ui/app.py','--workspace-root',workspace,'--fixture','--port','0'], {stdio:['ignore','pipe','inherit']});
    const [line] = await Promise.race([once(processHandle.stdout,'data'),
      once(processHandle,'exit').then(() => { throw Error('Fixture service exited before startup'); })]);
    return {processHandle, url:line.toString().trim().split(' ').pop()};
  }
  let server = await serve();
  const page = await browser.newPage({viewport:{width:320,height:800},hasTouch:true});
  const failures = [];
  async function audit(label) {
    await page.addScriptTag({content:axe.source});
    const report = await page.evaluate(() => axe.run({
      runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']},
    }));
    const issues = report.violations.map(({id,nodes}) => [id,nodes.map(node => node.target)]);
    if (issues.length) failures.push([label,issues]);
    console.log(label, JSON.stringify(issues));
  }
  async function shot(name) {
    if (process.env.SCREENSHOTS) await page.screenshot({path:join(process.env.SCREENSHOTS,name)});
  }
  async function reflow(label) {
    const result = await page.evaluate(() => ({
      viewport:document.documentElement.clientWidth, width:document.documentElement.scrollWidth,
    }));
    console.log(label, result);
    if (!baseline) assert.equal(result.width, result.viewport, label);
  }
  const heading = name => page.getByRole('heading',{name,exact:true}).waitFor();
  try {
    await page.goto(server.url);
    await page.getByText('Disconnected',{exact:true}).waitFor();
    await audit('320px light, disconnected');
    await reflow('320px light, disconnected reflow');
    await page.keyboard.press('Tab');
    console.log('First tab stop:', await page.locator(':focus').innerText());
    if (!baseline) {
      assert.equal(await page.locator(':focus').innerText(), 'Skip to workspace');
      await page.keyboard.press('Enter');
      assert.equal(await page.locator(':focus').getAttribute('id'), 'workspace-title');
    }
    if (!baseline) {
      await page.fill('#key','demo-rejected');
      await page.locator('#submit-key').press('Enter');
      await page.locator('#auth-error').getByText(/rejected|invalid|recognized/i).waitFor();
      assert.equal(await page.locator(':focus').getAttribute('id'),'key');
      assert.equal(await page.locator('#key').getAttribute('aria-invalid'),'true');
    }
    await page.fill('#key','demo-connect');
    await page.click('#submit-key');
    await heading('Daily price history');
    await page.fill('#symbol-input','AMD');
    await page.fill('#from','2026-12-14');
    if (!baseline) {
      await page.fill('#to','2026-12-13');
      await page.locator('#preview').press('Enter');
      await page.locator('#request-error').getByText(/on or after/).waitFor();
      await page.locator('#to[aria-invalid="true"]:focus').waitFor();
    }
    await page.fill('#to','2026-12-18');
    await page.locator('#preview').press('Enter');
    await heading('Request preview');
    if (!baseline) {
      assert.equal(await page.locator(':focus').getAttribute('id'), 'review');
      const preview = page.getByRole('table',{name:'Request details'});
      assert.deepEqual(await preview.getByRole('rowheader').allTextContents(),
        ['Ticker','Requested','Data format','Destination']);
      assert.equal(await page.locator('#period').innerText(),'From 2026-12-14 to 2026-12-18');
      await shot('request-preview-table.png');
    }
    await audit('320px light, preview');
    await reflow('320px light, preview reflow');
    if (baseline) await shot('accessibility-before.png');
    let failed = false;
    await page.route(/\/jobs\/[a-f0-9]{32}$/, async route => {
      if (!failed) {
        failed = true;
        return route.fulfill({status:503,json:{error:{code:'WORKER_UNAVAILABLE'}}});
      }
      await route.continue();
    });
    await page.locator('#download').press('Enter');
    await heading('Reconnecting to download');
    if (!baseline) {
      assert.match(await page.locator('#workspace-status').textContent(), /Reconnecting to download/);
      assert.equal(await page.locator(':focus').getAttribute('id'), 'activity-title');
    }
    await heading('Download saved');
    if (!baseline) assert.match(await page.locator('#workspace-status').textContent(), /Download saved/);
    await audit('320px light, partial download');
    await reflow('320px light, partial download reflow');
    await page.locator('#open-result').press('Enter');
    await page.locator('#dataset-title').waitFor();
    if (!baseline) assert.equal(await page.locator(':focus').getAttribute('id'), 'dataset-title');
    await page.locator('#dataset-coverage-label').press('Enter');
    await page.locator('#dataset-coverage').getByText('After last bar',{exact:true}).waitFor();
    await page.selectOption('#theme','dark');
    await audit('320px dark, saved result and gap');
    await reflow('320px dark, saved result reflow');
    const slider = page.locator('#dataset-session');
    await slider.press('End');
    const sliderSnapshot = await slider.ariaSnapshot();
    console.log('Chart slider:', sliderSnapshot);
    assert.match(sliderSnapshot,/Inspect session/);
    assert.match(await page.locator('#dataset-values').innerText(), /^2026-12-17/);
    await page.locator('#dataset-coverage-label').press('Enter');
    await page.setViewportSize({width:390,height:844});
    const chart = page.locator('#dataset-chart');
    await chart.scrollIntoViewIfNeeded();
    const bounds = await chart.boundingBox();
    await page.touchscreen.tap(bounds.x + 64,bounds.y + 70);
    assert.match(await page.locator('#dataset-values').innerText(), /^2026-12-14/);
    await slider.press('End');
    if (!baseline) {
      const region = page.getByRole('region',{name:'Saved daily bars'});
      const row = region.locator('tr[aria-current="true"]');
      assert.match(await row.innerText(), /2026-12-17/);
      const cdp = await page.context().newCDPSession(page);
      const {root} = await cdp.send('DOM.getDocument');
      const {nodeId} = await cdp.send('DOM.querySelector',{nodeId:root.nodeId,selector:'#dataset-session'});
      const {nodes} = await cdp.send('Accessibility.getPartialAXTree',{nodeId,fetchRelatives:false});
      assert.match(nodes[0].description.value, /2026-12-17 · Open .* Close/);
      await cdp.detach();
      assert(await region.evaluate(el => el.scrollWidth > el.clientWidth));
      await region.focus();
      await page.keyboard.press('ArrowRight');
      await page.waitForFunction(() => document.getElementById('dataset-table').scrollLeft > 0);
      assert(await region.evaluate(el => {
        const date = el.querySelector('td:first-child').getBoundingClientRect();
        return Math.abs(date.left - el.getBoundingClientRect().left) < 2;
      }));
      await page.locator('#dataset-view').scrollIntoViewIfNeeded();
      await shot('accessibility-mobile-dark.png');
      await region.getByRole('button',{name:'Volume',exact:true}).focus();
      const openColumn = region.getByRole('button',{name:'Open',exact:true});
      await openColumn.focus();
      assert(await openColumn.evaluate(el => {
        const date = el.closest('tr').firstElementChild.getBoundingClientRect();
        return el.getBoundingClientRect().left >= date.right;
      }), 'The focused sort button must clear the frozen date column.');
    }

    await page.setViewportSize({width:1280,height:900});
    await page.selectOption('#theme','light');
    await page.evaluate(() => { document.documentElement.style.fontSize = '200%'; });
    await audit('1280px light, 200% text');
    await reflow('200% text reflow');
    if (!baseline) await shot('accessibility-text-200.png');
    await page.evaluate(() => { document.documentElement.style.fontSize = ''; });
    const download = page.waitForEvent('download');
    await page.locator('#dataset-export').press('Enter');
    assert.equal(await (await download).failure(),null);
    const hash = new URL(page.url()).hash;
    server.processHandle.kill('SIGINT');
    await once(server.processHandle,'exit');
    server = await serve();
    await page.goto(server.url + '/' + hash);
    await page.locator('#dataset-title').waitFor();
    assert.equal(await page.locator('#dataset-rows tr').count(),4);
    await page.getByRole('link',{name:'New download',exact:true}).press('Enter');
    if (!baseline) {
      await page.locator('#workspace-title:focus').waitFor();
      await page.keyboard.press('Tab');
      await page.locator('#connection-panel summary:focus').waitFor();
      await shot('accessibility-focus-desktop.png');

      await page.setViewportSize({width:320,height:800});
      await page.getByRole('link',{name:'Pilot data',exact:true}).press('Enter');
      await page.locator('#pilot-title:focus').waitFor();
      await page.locator('#simulator summary').press('Enter');
      await page.locator('#connect').press('Enter');
      await page.getByRole('button',{name:'Review simulation'}).press('Enter');
      await page.locator('#gap').press('Enter');
      await heading('Synthetic sample result');
      await page.locator('#session-slider').press('End');
      assert.match(await page.locator('#workspace-status').innerText(), /2026-10-05.*Close 103/);
      await audit('320px light, fixture pilot');
      await reflow('320px light, fixture pilot reflow');
      assert.deepEqual(failures, []);
    }
    console.log(baseline ? 'Baseline recorded.' : 'PASS: accessibility rules, focus, progress recovery, touch, table scroll, export and restart.');
  } finally {
    server.processHandle.kill('SIGINT');
    await browser.close();
  }
}
run().catch(error => {console.error(error); process.exitCode = 1;});
