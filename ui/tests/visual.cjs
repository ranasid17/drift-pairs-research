// Run with Chrome, playwright-core and axe-core. Only synthetic data enters the capture directory.
const {chromium} = require('playwright-core');
const axe = require('axe-core');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync} = require('node:fs');
const {join} = require('node:path');
const {tmpdir} = require('node:os');
const assert = require('node:assert/strict');

const output = process.env.SCREENSHOTS || mkdtempSync(join(tmpdir(),'omk-visual-'));
mkdirSync(output,{recursive:true});
const failures = [];

async function walkthrough(zoom) {
  const root = mkdtempSync(join(tmpdir(),'omk-review-'));
  mkdirSync(join(root,'library'));
  const profile = join(root,'chrome');
  mkdirSync(join(profile,'Default'),{recursive:true});
  if (zoom) {
    // Chrome stores the default zoom level in logarithmic 1.2x steps.
    writeFileSync(join(profile,'Default','Preferences'),JSON.stringify({
      partition:{default_zoom_level:{x:Math.log(2)/Math.log(1.2)}}
    }));
  }
  const context = await chromium.launchPersistentContext(profile,{
    channel:'chrome',viewport:{width:1440,height:1000},reducedMotion:'reduce'
  });
  const page = context.pages()[0];
  page.setDefaultTimeout(15000);
  page.on('pageerror', e => failures.push(e.message));
  const server = spawn(process.env.PYTHON || 'python',
    ['ui/app.py','--fixture','--workspace-root',join(root,'library'),'--port','0'],
    {stdio:['ignore','pipe','inherit'],env:{...process.env,POLYGON_API_KEY:''}});
  const enter = async selector => {
    const control = page.locator(selector);
    await control.waitFor();
    await page.waitForFunction(sel=>!document.querySelector(sel)?.matches(':disabled'),selector);
    await control.press('Enter');
  };

  async function capture(name, target = page) {
    const session = await context.newCDPSession(target);
    for (const width of zoom ? [1440] : [1440,1024,390]) {
      const suffix = zoom ? '200pct' : width;
      await target.setViewportSize({width,height:1000});
      const view = await target.evaluate(async () => {
        await document.fonts.ready;
        return [innerWidth,document.documentElement.scrollWidth,devicePixelRatio];
      });
      if (view[0] !== width/(zoom ? 2 : 1) || view[1] > view[0]) failures.push([name,width,view]);
      const anchor = {
        'stock-preview':'#review',download:'#activity [aria-label="Missing session ranges"]','stock-chart':'#dataset-chart',
        'option-preview':'#opt-review','sparse-chain':'#opt-chart',import:'#import-result',
        comparison:'#compare-rows tr:first-child button',evidence:'#compare-detail',export:'#compare-export',
        health:'#health-panel',denial:'#health-evidence',rejections:'#import-errors',dense:'#compare-page'
      }[name];
      if (anchor) await target.locator(anchor).evaluate(el=>el.scrollIntoView({block:'center'}));
      if (name === 'sparse-chain') {
        await target.waitForFunction(()=>{
          const chart = document.querySelector('#opt-chart');
          return chart.width === Math.round(chart.clientWidth * devicePixelRatio);
        });
      }
      // Clipped screenshots misplace scrolled content at native browser zoom.
      // Capture the Chrome viewport directly and check the intended region for ink.
      const {data} = await session.send('Page.captureScreenshot',{format:'png'});
      const visible = await target.evaluate(async ({data,anchor})=>{
        const bytes = Uint8Array.from(atob(data),ch=>ch.charCodeAt(0));
        const bitmap = await createImageBitmap(new Blob([bytes],{type:'image/png'}));
        const canvas = new OffscreenCanvas(innerWidth,innerHeight);
        const ctx = canvas.getContext('2d');
        ctx.drawImage(bitmap,0,0,innerWidth,innerHeight);
        bitmap.close();
        const box = document.querySelector(anchor || 'h1').getBoundingClientRect();
        const left = Math.max(0,box.left), top = Math.max(0,box.top);
        const width = Math.min(innerWidth,box.right)-left, height = Math.min(innerHeight,box.bottom)-top;
        if (width < 1 || height < 1) return false;
        const pixels = ctx.getImageData(left,top,width,height).data;
        const shades = new Set();
        for (let i=0;i<pixels.length;i+=4) {
          shades.add(pixels[i]);
          if (shades.size > 10) return true;
        }
        return false;
      },{data,anchor});
      if (!visible) failures.push([name,suffix,'empty capture region']);
      writeFileSync(join(output,name+'-'+suffix+'.png'),data,'base64');
      const violations = await target.evaluate(() => axe.run({
        runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}
      }).then(result => result.violations.map(v=>[v.id,v.nodes.slice(0,3).map(n=>n.target)])));
      if (violations.length) failures.push([name,suffix,violations]);
      console.log(name,suffix,JSON.stringify(violations));
    }
    await session.detach();
  }

  try {
    const [line] = await Promise.race([
      once(server.stdout,'data'),
      once(server,'exit').then(()=>{throw Error('Server exited');})
    ]);
    const url = line.toString().trim().split(' ').pop();
    await page.goto(url);
    await page.addScriptTag({content:axe.source});
    await page.waitForSelector('#submit-key:enabled');
    await page.keyboard.press('Tab');
    assert.equal(await page.locator(':focus').innerText(),'Skip to workspace');
    await capture('start');
    await page.fill('#key','demo-connect');
    await enter('#key');
    await page.fill('#symbol-input','AMD');
    await page.fill('#from','2026-12-14');
    await page.fill('#to','2026-12-18');
    await enter('#preview');
    await page.waitForSelector('#review:visible');
    await capture('stock-preview');
    await enter('#download');
    await page.waitForSelector('#open-result:visible');
    await capture('download');
    await enter('#open-result');
    await page.waitForSelector('#dataset-rows tr');
    await capture('stock-chart');
    await enter('nav a[href="#new"]');
    await page.selectOption('#asset-type','options');
    await page.fill('#opt-symbol','XLE');
    await page.fill('#opt-from','2025-12-02');
    await page.fill('#opt-to','2025-12-03');
    await enter('#opt-find');
    await page.selectOption('#opt-expiry','2025-12-19');
    await page.selectOption('#opt-low','90');
    await page.selectOption('#opt-high','90');
    await enter('#opt-preview');
    await page.waitForSelector('#opt-download:visible');
    await enter('#opt-review summary');
    await capture('option-preview');
    await enter('#opt-download');
    await page.waitForSelector('#opt-open:visible',{timeout:60000});
    await enter('#opt-open');
    await page.waitForSelector('#opt-strikes button');
    await page.selectOption('#opt-session','2025-12-03');
    await page.locator('#opt-strikes').getByText('No bar').first().press('Enter');
    await capture('sparse-chain');
    if (!zoom) {
      const history = page.getByRole('region',{name:'Contract history'});
      await history.press('ArrowRight');
      await page.waitForFunction(()=>document.querySelector('#opt-detail .scroll').scrollLeft>0);
    }
    await enter('nav a[href="#import"]');
    await enter('#open-example');
    await page.waitForSelector('#example-summary a');
    await capture('import');
    await enter('#example-summary a');
    await page.waitForSelector('#import-rows button');
    await enter('#compare-panel > summary');
    for (const [selector,source] of [['#compare-base','SYNTHETIC A'],['#compare-next','SYNTHETIC B']]) {
      const id = await page.locator('#import-rows tr').filter({hasText:source}).getAttribute('data-import-id');
      await page.selectOption(selector,id);
    }
    await enter('#compare-check');
    await enter('#compare-open');
    const revised = page.getByRole('button',{name:'Revised',exact:true});
    await revised.hover();
    await page.locator('#compare-filter').focus();
    await page.keyboard.press('Tab');
    assert.equal(await page.locator(':focus').getAttribute('aria-label'),'Daily option differences');
    await page.keyboard.press('Tab');
    assert(await revised.evaluate(el=>document.activeElement===el));
    await capture('comparison');
    assert(await revised.evaluate(el=>el.matches(':focus-visible') && getComputedStyle(el).outlineStyle==='solid'));
    await revised.press('Enter');
    await capture('evidence');
    await page.keyboard.press('Escape');
    assert(await revised.evaluate(el=>el===document.activeElement));
    await enter('#compare-export summary');
    await enter('#replay-panel summary');
    await capture('export');
    const file = page.waitForEvent('download');
    await enter('#export-html');
    const report = await context.newPage();
    await report.setContent(readFileSync(await (await file).path(),'utf8'));
    await report.evaluate(axe.source);
    await capture('report',report);
    const results = report.getByRole('region',{name:'Daily results'});
    assert(await results.evaluate(el=>el.scrollWidth>el.clientWidth));
    await results.press('ArrowRight');
    await report.waitForFunction(()=>document.querySelector('section').scrollLeft>0);
    await results.evaluate(el=>el.scrollTo(0,0));
    await report.pdf({path:join(output,zoom?'print-zoom.pdf':'print.pdf'),preferCSSPageSize:true});
    await report.close();
    await enter('#compare-panel > summary');
    const row = page.locator('#import-rows tr').filter({hasText:'SYNTHETIC A'});
    await row.getByRole('button',{name:/Health/}).press('Enter');
    await page.waitForSelector('#health-body button');
    await page.selectOption('#theme','dark');
    await capture('health');
    await page.getByRole('button',{name:/^denied /}).press('Enter');
    await capture('denial');
    await page.keyboard.press('Escape');
    await enter('#health-close');
    await page.selectOption('#theme','light');
    for (const close of ['6.10','6.15']) {
      await enter('nav a[href="#import"]');
      const rows = Array.from({length:125},(_,i)=>
        'TESTLONG99,2025-01-02,2025-12-19,call,'+(i+25)+',6,7,5,'+close+',12');
      const csv = ['underlying,session,expiration,right,strike,open,high,low,close,volume',...rows,'bad'].join('\n');
      await page.setInputFiles('#import-prices',{name:'long-contracts.csv',mimeType:'text/csv',buffer:Buffer.from(csv)});
      await enter('#import-preview');
      await page.waitForSelector('#import-save:enabled');
      if (close === '6.10') await capture('rejections');
      await enter('#import-save');
      await page.waitForSelector('#import-rows tr:nth-child('+(close==='6.10'?4:5)+')');
    }
    const ids = await page.locator('#import-rows tr').filter({hasText:'CSV'}).evaluateAll(rows=>rows.map(r=>r.dataset.importId));
    await enter('#compare-panel > summary');
    await page.selectOption('#compare-base',ids[1]);
    await page.selectOption('#compare-next',ids[0]);
    await enter('#compare-check');
    await enter('#compare-open');
    await page.waitForSelector('#compare-rows tr:nth-child(50)');
    const differences = page.getByRole('region',{name:'Daily option differences'});
    await differences.press('End');
    await page.waitForFunction(()=>{
      const region = document.querySelector('#compare-results>.scroll');
      return region.scrollTop + region.clientHeight >= region.scrollHeight - 1;
    });
    await enter('#compare-more');
    assert.match(await page.textContent('#compare-page'),/51–100 of 125/);
    assert(await differences.evaluate(el=>el===document.activeElement));
    await capture('dense');
    assert.equal(await page.locator('#compare-results>.scroll').evaluate(el=>el.scrollTop),0);
  } finally {
    server.kill();
    await context.close();
    rmSync(root,{recursive:true,force:true,maxRetries:3});
  }
}

(async()=>{
  console.log(output);
  await walkthrough(false);
  await walkthrough(true);
  assert.deepEqual(failures,[]);
})().catch(e=>{console.error(e);process.exitCode=1;});
