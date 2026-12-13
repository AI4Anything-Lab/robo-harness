// Test the exact generated page in an installed Chrome, both offline and at a mocked origin.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {chromium} from 'playwright-core';
import {policyChanges} from './changes.js';

for(const [a,b] of [['a\nb\nc\n','a\nb\nc\n'],['a\nb\nc','d\nb\na'],['\n','a\n\n'],['a\rb\nc','a\rb\nd']]){
  const result=policyChanges(a,b,true);
  for(const [source,key] of [[a,'a'],[b,'b']]){
    const kept=result.rows.filter(r=>r[key]!=null);
    assert.deepEqual(kept.map(r=>r.source),source.replace(/\n$/,'').split('\n'));
    assert(kept.every((row,i)=>row[key]===i+1));
  }
}

if (!process.argv[2]) throw Error('Pass a path to the extracted robo-lab.html');
const file=resolve(process.argv[2]);
const url=pathToFileURL(file).href;
const origin='https://robo.example/lab/';
const browser=await chromium.launch({
  ...(process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {channel:'chrome'}),
  args:['--enable-unsafe-swiftshader']
});
const scratch=await mkdtemp(join(tmpdir(),'robo-test-'));
const errors=[];
const unexpected=[];
const context=await browser.newContext({
  viewport:{width:1440,height:922},locale:'en-US',permissions:['clipboard-read','clipboard-write']
});
context.setDefaultTimeout(10000);
context.on('page',p=>{
  p.on('pageerror',e=>errors.push(e.message));
  p.on('console',m=>{if(m.type()==='error') errors.push(m.text().slice(0,200))});
});
await context.route(/^https?:/,route=>{
  if(route.request().url()===origin && route.request().resourceType()==='document'){
    return route.fulfill({path:file,contentType:'text/html; charset=utf-8'});
  }
  unexpected.push(route.request().url());
  return route.abort();
});
async function pixels(p) {
  return p.locator('#surface').evaluate(canvas=>{
    const c=document.createElement('canvas');
    c.width=160; c.height=120;
    const ctx=c.getContext('2d');
    ctx.drawImage(canvas,0,0,160,120);
    const v=ctx.getImageData(0,0,160,120).data;
    let red=0,green=0,hash=0;
    for(let i=0;i<v.length;i+=4) {
      red+=v[i]>140 && v[i+1]<105 && v[i+2]<100;
      green+=v[i+1]>80 && v[i]<75 && v[i+2]<140;
      hash=Math.imul(hash^v[i],16777619);
    }
    return {red,green,hash};
  });
}
async function framing(p){
  const stats=await pixels(p);
  assert(stats.red>5 && stats.green>5,JSON.stringify(stats));
  return stats.hash;
}
async function shot(p,name){
  if(process.env.SHOTS)await p.screenshot({path:join(process.env.SHOTS,name+'.png'),fullPage:true});
}
async function fits(p){
  const problems=await p.evaluate(()=>{
    const selectors='header,nav,#viewbar,#jumps,.transport,#footer,.summary,.now,dialog[open],#cases button,#jumps button';
    const bad=[...document.querySelectorAll(selectors)].filter(e=>e.clientWidth&&e.scrollWidth>e.clientWidth+1).map(e=>e.id||e.textContent.slice(0,30));
    if(document.documentElement.scrollWidth>innerWidth)bad.push('page');
    return bad;
  });
  assert.deepEqual(problems,[],JSON.stringify(p.viewportSize()));
}
async function share(p){
  await p.click('#share');
  await p.waitForSelector('#message:visible');
  return p.evaluate(()=>navigator.clipboard.readText());
}
async function download(p,selector,path){
  const pending=p.waitForEvent('download');
  await p.click(selector);
  const source=await pending;
  await source.saveAs(path);
}
async function seek(p,n){
  await p.locator('#seek').evaluate((e,v)=>{e.value=v;e.dispatchEvent(new Event('input'))},n);
}
try{
  const p=await context.newPage();
  await p.goto(origin);
  await p.waitForSelector('#surface:visible');
  const repository='https://github.com/AI4Anything-Lab/robo-harness';
  assert.equal(await p.getAttribute('#repo','href'),repository);
  assert.equal(await p.getAttribute('#method','href'),repository+'/blob/main/docs/stack100.md');
  await fits(p);
  const first=await framing(p);
  assert.equal(await p.locator('#seek').inputValue(),'88');
  await p.keyboard.press('ArrowLeft');
  assert.equal(await p.locator('#seek').inputValue(),'87');
  await p.click('#after');
  assert.equal(await p.locator('#seek').inputValue(),'88');
  await p.click('#jumps button:first-child');
  assert.notEqual(await framing(p),first);
  await p.selectOption('#speed','2');
  await p.click('#play');
  await p.waitForFunction(()=>Number(document.querySelector('#seek').value)>4);
  await p.click('#play');
  assert.equal(await p.getAttribute('#play','title'),'Play');
  await seek(p,88);
  const box=await p.locator('#surface').boundingBox();
  const x=box.x+box.width*.28,y=box.y+box.height*.45;
  await p.mouse.move(x,y);
  await p.mouse.down();
  await p.mouse.move(x+68,y+19,{steps:5});
  await p.mouse.up();
  await p.waitForTimeout(160);
  assert.notEqual(await framing(p),first);
  await p.click('#in');
  const posed=await share(p);
  assert(posed.startsWith(origin+'#seed=1203&f=88'));
  assert(posed.includes('pose='));
  const copy=await context.newPage();
  await copy.goto(posed);
  await copy.waitForTimeout(200);
  const again=await share(copy);
  assert.equal(again,posed);
  await copy.close();
  await p.click('#reset');
  assert.equal(await framing(p),first);
  for(const camera of ['wide','top','detail']){
    await p.click('[data-camera='+camera+']');
    await framing(p);
    await shot(p,'check-'+camera);
  }
  for(const mode of ['a','b','both']){
    await p.click('[data-mode='+mode+']');
    assert.equal(await p.locator('#overlay section:visible').count(),mode==='both'?2:1);
    await framing(p);
  }
  if(await p.isVisible('#full')){
    await p.click('#full');
    await p.waitForFunction(()=>document.fullscreenElement!==null);
    await framing(p);
    await p.click('#full');
    await p.waitForFunction(()=>!document.fullscreenElement);
  }
  for(const seed of [1203,1204,1217,1225,2025,2297]){
    await p.click('[data-case="'+seed+'"]');
    assert((await p.innerText('#seed')).includes(String(seed)));
    await fits(p);
    if(seed===2025)await shot(p,'check-release');
    await p.click('#compareCode');
    await fits(p);
    assert(await p.locator('#patch .add').count()>0);
    if(seed===1203){
      assert.equal(await p.locator('#policyA option').count(),2);
      await p.selectOption('#policyA','1');
      await p.check('#showAll');
      assert.equal(await p.locator('#patch .gap').count(),0);
    }
    if(seed===2025){
      assert.equal(await p.textContent('#counts'),'+2  −1');
      assert.equal(await p.innerText('#patch .remove span'),'− A67');
      assert.equal(await p.innerText('#patch .remove button'),'5.20 s');
      assert.equal(await p.innerText('#patch .add button'),'5.25 s');
      assert.equal(await p.innerText('#patch .remove mark'),'0.03');
      assert.equal(await p.innerText('#patch .add mark'),'0.024');
      assert((await p.innerText('#patch .add:has(button) code')).includes('0.024'));
      await shot(p,'check-changes');
    }
    await p.click('#changeClose');
    for(const side of [0,1]){
      await p.locator('.code').nth(side).click();
      await fits(p);
      if(seed===2297&&side===0){
        assert.equal(await p.locator('#code .active').count(),0);
        assert.equal(await p.innerText('.track[data-side="0"] .move'),'No motion');
      }else{
        assert.equal(await p.locator('#code .active').count(),1);
        const line=await p.innerText('#code .active span');
        assert((await p.locator('.code').nth(side).innerText()).startsWith('L'+line+' '));
      }
      const local=join(scratch,'source.txt');
      await download(p,'#download',local);
      const hash=createHash('sha256').update(await readFile(local)).digest('hex');
      assert((await p.innerText('#digest')).includes(hash));
      await p.click('#close');
    }
    await p.click('#repro');
    assert.equal(await p.getAttribute('#checkout','href'),repository);
    assert(!(await p.innerText('#disclosure')).includes('robo-lab'));
    const cmd=await p.innerText('#cmd');
    assert(cmd.includes('--seeds '+seed+' ') && cmd.endsWith('--orbit --open'));
    await p.click('#copy');
    await p.waitForFunction(()=>document.querySelector('#copied').textContent==='Copied');
    assert.equal(await p.evaluate(()=>navigator.clipboard.readText()),cmd);
    await p.keyboard.press('Escape');
  }
  await p.click('#results');
  await shot(p,'check-scores');
  assert.equal(await p.locator('#dots button').count(),100);
  assert.equal(await p.locator('#totals tbody tr').count(),7);
  await p.selectOption('#policyPick','rgbd');
  assert.equal(await p.locator('#dots [data-state=error]').count(),7);
  await p.click('#dots [data-index="21"]');
  assert((await p.innerText('#chosenSeed')).includes('2021'));
  assert((await p.innerText('#layout')).includes('Stopped'));
  await p.click('[data-set="stack-next100"]');
  assert.equal(await p.locator('#totals tbody tr').count(),4);
  await p.click('[data-set="stack-recovery100"]');
  assert.equal(await p.locator('#totals tbody tr').count(),2);
  await p.click('[data-set="stack-release100"]');
  await p.selectOption('#policyPick','selected');
  assert.equal(await p.locator('#dots [data-state=failed]').count(),1);
  await p.click('#dots [data-index="97"]');
  await p.click('#inspectLayout');
  assert.equal(await p.locator('.track .status').allTextContents().then(x=>x.join('/')),'Failed/Passed');
  await shot(p,'case-2297');
  await p.click('#depth');
  assert.equal(await p.locator('#points circle').count(),47);
  assert((await p.innerText('#readings')).includes('90.277 mm'));
  await shot(p,'raw-cloud');
  await p.click('[data-filter="1"]');
  assert.equal(await p.locator('#points circle').count(),46);
  assert((await p.innerText('#readings')).includes('42.316 mm'));
  await shot(p,'filtered-cloud');
  await p.click('#cloudCode');
  assert((await p.innerText('#patch')).includes('kept'));
  await p.click('#changeClose');
  await p.click('#tune');
  assert.equal(await p.locator('#grid button').count(),35);
  assert.equal(await p.locator('#grid button[data-state=passed]').count(),27);
  assert.equal(await p.innerText('#setting'),'29 mm · 4 steps');
  await shot(p,'grid-desktop');
  await p.keyboard.press('ArrowUp');
  assert.equal(await p.innerText('#settingState'),'Failed');
  await p.click('[data-metric="stable"]');
  assert.equal(await p.innerText('#grid [aria-pressed=true]'),'×19');
  await p.click('#fastest');
  const recipe='./robo compare stack --seeds 2025 --release-mm 29 --settle-steps 4 --orbit --open';
  await p.click('#tuneCopy');
  await p.waitForFunction(()=>document.querySelector('#tuneCopied').textContent==='Copied');
  assert.equal(await p.evaluate(()=>navigator.clipboard.readText()),recipe);
  await p.click('#tuneCode');
  assert((await p.innerText('#patch')).includes('0.029'));
  assert((await p.innerText('#patch')).includes('settle_steps=4'));
  await p.locator('#patch .add button').first().click();
  assert.equal(await p.inputValue('#seek'),'104');
  await p.click('#repro');
  assert.equal(await p.innerText('#cmd'),recipe);
  await p.click('#dismiss');
  const trialURL=await share(p);
  assert(trialURL.includes('mm=29&steps=4'));
  await shot(p,'selected-pair');
  await p.click('#tuneHere');
  await p.click('#grid button[data-recipe="30-5"]');
  await p.click('#tuneCode');
  assert.equal(await p.innerText('#patch'),'No line changes');
  await p.click('#changeClose');
  await p.click('[data-case="1203"]');
  for(const width of [320,375,390,480,481,600,700,701,840,841,940,941,1024,1280,1440]){
    await p.setViewportSize({width,height:width<700?830:900});
    await p.waitForTimeout(80);
    await fits(p);
    if(width===320||width===390||width===1024)await shot(p,'check-'+width);
    await framing(p);
    await p.click('#language');
    await fits(p);
    if(width===320||width===390){
      await p.click('#results');
      await fits(p);
      await shot(p,'scores-'+width);
      await p.click('#scoreClose');
      await p.click('#tune');
      await fits(p);
      await shot(p,'grid-zh-'+width);
      await p.click('#tuneClose');
    }
    await p.click('#language');
    if(width===320||width===390||width===701){
      await p.click('#tune');
      await fits(p);
      await shot(p,'grid-en-'+width);
      await p.click('#tuneClose');
    }
  }
  await p.close();
  const offline=await context.newPage();
  await offline.setViewportSize({width:390,height:844});
  await offline.goto(url+'#lang=zh&seed=2025&f=117&view=top&mode=a');
  assert.equal(await offline.getAttribute('html','lang'),'zh-CN');
  await framing(offline);
  await offline.click('#in');
  const saved=join(scratch,'portable.html');
  await download(offline,'#share',saved);
  const view=await pixels(offline);
  await offline.goto(pathToFileURL(saved).href);
  await offline.waitForTimeout(200);
  assert.equal(await offline.locator('#seek').inputValue(),'117');
  assert.equal(await offline.getAttribute('[data-mode=a]','aria-pressed'),'true');
  assert.equal(await offline.getAttribute('[data-camera=top]','aria-pressed'),'true');
  assert(Math.abs((await pixels(offline)).red-view.red)<15);
  await offline.close();
  const tune=await context.newPage();
  await tune.goto(url+'#lang=zh&seed=2025&mode=both&mm=27&steps=3&view=samples&f=133');
  const exported=join(scratch,'tuned.html');
  await download(tune,'#share',exported);
  await tune.goto(pathToFileURL(exported).href);
  assert.equal(await tune.inputValue('#seek'),'133');
  assert.equal(await tune.innerText('.track[data-side="1"] .status'),'未通过');
  await tune.click('#repro');
  assert((await tune.innerText('#cmd')).includes('--release-mm 27 --settle-steps 3'));
  await tune.close();
  const changed=await context.newPage();
  await changed.setViewportSize({width:320,height:710});
  await changed.goto(url+'#lang=zh&seed=2025&view=detail&mode=b&panel=changes');
  assert.equal(await changed.innerText('#changeTitle'),'对比代码');
  await fits(changed);
  await shot(changed,'check-changes-mobile');
  await changed.click('#patch .add button');
  assert.equal(await changed.locator('#seek').inputValue(),'105');
  assert.equal(await changed.getAttribute('[data-mode=both]','aria-pressed'),'true');
  assert((await changed.locator('.code').nth(1).innerText()).startsWith('L68 '));
  await changed.click('#compareCode');
  await changed.click('#patch .remove button');
  assert.equal(await changed.locator('#seek').inputValue(),'104');
  assert((await changed.locator('.code').first().innerText()).startsWith('L67 '));
  await changed.close();
  const fallback=await context.newPage();
  await fallback.addInitScript(()=>{
    const get=HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext=function(type,...args){
      return type==='webgl2'?null:get.call(this,type,...args);
    };
  });
  await fallback.goto(url+'#seed=1203&f=75&mode=both');
  assert(await fallback.locator('#surface').isHidden());
  await fallback.waitForFunction(()=>[...document.querySelectorAll('#samples img')].every(i=>i.naturalWidth>0));
  await shot(fallback,'check-fallback');
  for(const side of [0,1]){
    const sample=Number(await fallback.locator('#samples img').nth(side).getAttribute('data-sample'));
    assert.equal(await fallback.locator('.time').nth(side).innerText(),(sample/20).toFixed(2)+' s');
  }
  assert.deepEqual(unexpected,[]);
  assert.deepEqual(errors,[]);
  console.log('Passed hosted, offline, 3D, camera fallback, scores, downloads, clipboard and responsive layout checks.');
} finally {
  if(errors.length||unexpected.length)console.log({errors,unexpected});
  await browser.close();
  await rm(scratch,{recursive:true,force:true});
}
