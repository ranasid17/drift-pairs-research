// Maintainer worksheet. Use synthetic inputs only, with no network or provider.
const assert = require('node:assert/strict');
const {join, resolve} = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright-core');
const axe = require('axe-core');

async function test() {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({reducedMotion:'reduce'});
    const errors = [];
    page.on('pageerror',error=>errors.push(error.message));
    page.on('request',request=>{
      if (!request.url().startsWith('file:')) errors.push('Unexpected network request');
    });
    await page.context().setOffline(true);
    await page.goto(pathToFileURL(resolve('docs/BETA.html')).href);
    await page.evaluate(axe.source);
    const session = index => page.getByRole('button',{name:'Session '+index});
    const field = name => page.locator('fieldset:visible [name="'+name+'"]');
    const progress = () => page.innerText('#progress');
    assert(await field('setup').isHidden());
    assert(await page.isDisabled('#print'));
    await session(5).focus();
    await page.keyboard.press('Tab');
    assert(await field('consent').evaluate(el=>el===document.activeElement && el.matches(':focus-visible')));
    await page.keyboard.press('Space');
    for (let i=1;i<=5;i++) {
      await session(i).click();
      if (i!==1) await field('consent').check();
      await field('setup').fill('420');
      await field('first').fill('62');
      await field('elapsed').fill(i===5?'300':'299');
      await field('outcome').selectOption('Unaided');
      await field('file').selectOption(i<=3?'Imported':'Declined');
      await field('finding').selectOption(i<=2?'Check replaced':'Neither');
      await field('blocker').selectOption('None');
      await field('followup').selectOption('Declined');
      if (i<5) assert.match(await progress(),/In progress/);
    }
    assert.match(await progress(),/All three goals met/);
    assert.deepEqual(await page.locator('tbody td[id]').allTextContents(),['4','3','2']);
    assert(await page.isEnabled('#print'));
    assert.match(await page.innerText('#timings'),/Setup seconds 420 .*First finding seconds 62/);
    await page.keyboard.press('Tab');
    for (const width of [1440,1024,390,320]) {
      await page.setViewportSize({width,height:900});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      const issues = await page.evaluate(()=>axe.run({runOnly:{type:'tag',
        values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}}).then(r=>r.violations.map(v=>v.id)));
      assert.deepEqual(issues,[]);
      if (process.env.SCREENSHOTS) await page.screenshot({
        path:join(process.env.SCREENSHOTS,'beta-'+width+'.png'),fullPage:true});
    }
    await page.emulateMedia({media:'print'});
    assert(await page.locator('#entries').isHidden());
    assert(await page.locator('#results').isVisible());
    await page.emulateMedia({media:'screen'});
    await session(1).click();
    await field('file').selectOption('Blocked');
    assert.equal(await page.innerText('#files'),'2');
    assert.match(await page.innerText('#attempts'),/3 attempted · 1 blocked/);
    assert.match(await progress(),/Review missed goals/);
    await field('file').selectOption('Imported');
    await field('first').fill('360');
    assert.match(await progress(),/4 of 5/);
    await field('first').fill('90');
    await field('outcome').selectOption('Help needed');
    assert.match(await progress(),/Review missed goals/);
    await field('outcome').selectOption('Setup blocked');
    assert.deepEqual(await page.locator('tbody td[id]').allTextContents(),['3','2','1']);
    await field('consent').uncheck();
    assert.match(await progress(),/4 of 5/);
    assert(await page.isDisabled('#print'));
    await page.emulateMedia({media:'print'});
    assert(await page.locator('#results').isHidden());
    await page.emulateMedia({media:'screen'});
    await field('consent').check();
    assert.equal(await field('setup').inputValue(),'');
    await page.reload();
    assert.match(await progress(),/0 of 5/);
    assert.deepEqual(errors,[]);
  } finally {
    await browser.close();
  }
}
test().catch(error=>{console.error(error);process.exitCode=1;});
