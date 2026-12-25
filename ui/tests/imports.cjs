const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync, readFileSync, existsSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join, delimiter} = require('node:path');
const {chromium} = require('playwright-core');

async function run() {
  const workspace = mkdtempSync(join(tmpdir(), 'omk-import-'));
  const spy = join(workspace, 'network-spy');
  const browser = await chromium.launch({channel:'chrome'});
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(7000);
  let server;
  async function launch() {
    server = spawn(process.env.PYTHON || 'python',
      ['ui/app.py','--workspace-root',workspace,'--port','0'],
      {stdio:['ignore','pipe','inherit'],env:{...process.env, POLYGON_API_KEY:'',
        PYTHONPATH:['ui/tests','src'].join(delimiter),DRIFT_NETWORK_SPY:spy}});
    const [line] = await once(server.stdout,'data');
    const url = line.toString().trim().split(' ').pop();
    await page.unrouteAll();
    await page.route('**/*', route => {
      if (new URL(route.request().url()).origin === new URL(url).origin) return route.continue();
      errors.push('Outbound browser request');
      return route.abort();
    });
    await page.goto(url + '#import');
    await page.waitForSelector('#import-preview:enabled',{state:'attached'});
  }
  try {
    await launch();
    const oversized = {name:'large.csv',mimeType:'text/csv',buffer:Buffer.alloc(12*1024*1024+1)};
    await page.setInputFiles('#import-prices',oversized);
    await page.click('#import-preview');
    assert.match(await page.textContent('#import-status'),/file sizes/);
    if (process.env.LARGE_IMPORT) {
      page.setDefaultTimeout(60000);
      const csv = readFileSync(process.env.LARGE_IMPORT);
      const chooseLarge = buffer => page.setInputFiles('#import-prices',{name:'large.csv',mimeType:'text/csv',buffer});
      await chooseLarge(Buffer.concat([csv,Buffer.from('extra\n')]));
      await page.click('#import-preview');
      await page.waitForFunction(()=>document.querySelector('#import-status').textContent.includes('size limits'));
      await chooseLarge(csv);
      await page.click('#import-preview');
      await page.waitForSelector('#import-save:enabled');
      assert.match(await page.textContent('#import-counts'),/100000 prices .*0 rejected/);
      await page.click('#import-save');
      await page.getByRole('button',{name:/Health for/}).click();
      await page.waitForSelector('#health-body button');
      assert.match(await page.textContent('#health-matches'), /of 100000 matching/);
      await page.selectOption('#health-filters [name=session]','2025-01-02');
      assert.match(await page.textContent('#health-matches'), /of 20000 matching/);
      await page.click('#health-next');
      assert.match(await page.textContent('#health-matches'), /51–100 /);
      assert.deepEqual(errors,[]);
      assert(!existsSync(spy));
      console.log('Large import, limit rejection and Data Health passed');
      return;
    }
    await page.setInputFiles('#import-prices',{name:'bad.zip',mimeType:'application/zip',buffer:Buffer.from('broken')});
    await page.click('#import-preview');
    await page.waitForFunction(()=>document.querySelector('#import-status').textContent.includes('file format'));
    const original = readFileSync('docs/examples/option-prices.csv','utf8');
    const choose = value => page.setInputFiles('#import-prices',{name:'prices.csv',mimeType:'text/csv',buffer:Buffer.from(value)});
    await choose(original.split('\n')[0]+'\nbad\n');
    await page.click('#import-preview');
    await page.waitForSelector('#import-save:disabled');
    await page.click('#import-clear');
    await choose(original+'bad\n');
    await page.click('#import-preview');
    await page.waitForSelector('#import-errors li');
    assert.match(await page.textContent('#import-counts'),/1 price .*1 rejected .*unknown/);
    for (const width of [390,1440]) {
      await page.setViewportSize({width,height:850});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await page.screenshot({path:join(workspace,'preview-'+width+'.png'),fullPage:true});
    }
    await page.click('#import-save');
    await page.waitForSelector('#import-rows button');
    await page.click('#compare-panel summary');
    await page.click('#replay-panel summary');
    assert.equal(await page.locator('#compare-base option').count(),1);
    assert(await page.isDisabled('#compare-check'));
    const single = await page.evaluate(async () => {
      const id = document.getElementById('compare-base').value;
      const pair = {baseline:id,candidate:id};
      const {revision} = await window.optionsApi('compare',pair);
      return (await window.optionsApi('comparison-export',{...pair,revision,format:'recipe'})).content;
    });
    await uploadRecipe(JSON.stringify(single));
    await page.waitForSelector('#compare-open');
    assert.match(await page.textContent('#compare-scope'),/Replay verified/);
    await page.click('#import-rows button');
    await page.waitForSelector('#import-errors li');
    assert.match(await page.textContent('#import-heading'),/Saved/);
    await page.click('#open-example');
    await page.waitForSelector('#example-summary a');
    assert.match(await page.textContent('#example-summary'), /6 successful requests · 1 empty · 1 denied · 1 interrupted/);
    server.kill();
    await once(server,'exit');
    await launch();
    await page.click('a[href="#saved"]');
    await page.click('#compare-panel summary');
    await page.click('#compare-check');
    await page.waitForSelector('#compare-open');
    assert.match(await page.textContent('#compare-scope'), /8 shared/);
    await page.click('#compare-open');
    assert.match(await page.textContent('#compare-counts'), /Revised 1/);
    assert.match(await page.textContent('#compare-counts'), /Added 1/);
    for (const width of [1440,390]) {
      await page.setViewportSize({width,height:850});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await page.screenshot({path:join(workspace,'compare-'+width+'.png'),fullPage:true});
      const revised = page.getByRole('button',{name:'Revised',exact:true});
      await revised.focus();
      await page.keyboard.press('Enter');
      await page.waitForSelector('#compare-detail[open]');
      assert.match(await page.textContent('#compare-fields'), /6.106.15/);
      await page.keyboard.press('Escape');
      assert(await revised.evaluate(el => document.activeElement === el));
    }
    await page.click('#compare-export summary');
    for (const width of [390,1440]) {
      await page.setViewportSize({width,height:850});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await page.screenshot({path:join(workspace,'exports-'+width+'.png'),fullPage:true});
    }
    async function download(kind) {
      const [file] = await Promise.all([page.waitForEvent('download'),page.click('#export-'+kind)]);
      const path = join(workspace,file.suggestedFilename());
      await file.saveAs(path);
      return readFileSync(path,'utf8');
    }
    const recipeText = await download('recipe');
    assert.doesNotMatch(recipeText,/6\.15|TEST|2025-01|prices:2|Synthetic/);
    assert.equal(JSON.parse(recipeText).rules.tolerance,'0');
    assert.equal(JSON.parse(await download('json')).rows.length,8);
    const html = await download('html');
    const printable = await browser.newPage();
    await printable.context().setOffline(true);
    await printable.setContent(html);
    assert.equal(await printable.locator('tbody tr').count(),8);
    assert.match(await printable.textContent('tbody'),/6\.15/);
    await printable.emulateMedia({media:'print'});
    assert((await printable.pdf({preferCSSPageSize:true})).length > 1000);
    await printable.close();
    await page.click('#replay-panel summary');
    async function uploadRecipe(text) {
      await page.setInputFiles('#replay-file', {name:'recipe.json',mimeType:'application/json',buffer:Buffer.from(text)});
      await page.click('#replay-check');
    }
    await uploadRecipe(recipeText);
    await page.waitForSelector('#compare-open');
    assert.match(await page.textContent('#compare-scope'),/Replay verified/);
    await page.click('#compare-open');
    assert.match(await page.textContent('#compare-counts'), /Revised 1/);
    const changed = JSON.parse(recipeText);
    changed.rules.tolerance = '1';
    await uploadRecipe(JSON.stringify(changed));
    await page.waitForFunction(()=>document.querySelector('#compare-scope').textContent.includes('calendar differ'));
    assert(await page.isHidden('#compare-results'));
    assert(await page.isHidden('#compare-open'));
    await page.getByRole('button',{name:/SYNTHETIC B/}).click();
    await page.waitForSelector('#example-summary a');
    assert.match(await page.textContent('#import-counts'), /6 prices/);
    assert.match(await page.textContent('#import-sample'), /6.15/);
    await page.click('#example-summary a');
    await page.getByRole('button',{name:/SYNTHETIC PRICES/}).click();
    await page.waitForFunction(()=>document.querySelector('#import-counts').textContent.includes('unknown'));
    assert.deepEqual(errors,[]);
    assert(!existsSync(spy));
    console.log(workspace);
  } finally {
    server?.kill();
    await browser.close();
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
