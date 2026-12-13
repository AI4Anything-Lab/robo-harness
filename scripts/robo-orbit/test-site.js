import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, readdir, stat} from 'node:fs/promises';
import {join} from 'node:path';
import {gunzipSync, gzipSync} from 'node:zlib';
import {chromium} from 'playwright-core';
import {unzipSync} from 'fflate';
import {unpackPoses,unpackStudy} from './web.js';
import {hydrate,variants} from './release.js';

const [, , root, archive]=process.argv;
if(!root||!archive)throw Error('Pass the generated site directory and original HTML');
const origin='https://lab.example/stack/';
const extract=text=>JSON.parse(text.split('id="data">')[1].split('</script>')[0]);
const index=await readFile(join(root,'index.html'),'utf8');
const repository='https://github.com/AI4Anything-Lab/robo-harness';
assert(index.includes('id="skipToCode" href="'+repository+'"'));
assert(index.includes('id="offline" href="robo-lab.zip" download'));
const offline=await readFile(join(root,'robo-lab.zip'));
const extracted=unzipSync(offline);
assert.deepEqual(Object.keys(extracted),['robo-lab.html']);
assert((await readFile(archive)).equals(extracted['robo-lab.html']));
const core=unpackStudy(extract(index));
const original=extract(await readFile(archive,'utf8'));
const {assets,...expanded}=core;
const unpack=async key=>JSON.parse(gunzipSync(await readFile(join(root,assets[key]))));
const overview=await unpack('overview');
assert.equal(new Set(overview.map(item=>item.link)).size,8);
for(const mesh of overview){
  const count=Buffer.from(mesh.points,'base64').length/6;
  const faces=Buffer.from(mesh.faces,'base64');
  assert(count>0&&faces.length>0&&faces.length%6===0);
  for(let i=0;i<faces.length;i+=2)assert(faces.readUInt16LE(i)<count);
}
expanded.geometry.meshes=[
  ...(await Promise.all(Array.from({length:8},(_,i)=>unpack('arm'+i)))).flat(),
  ...await unpack('hand')
];
for(const c of expanded.cases){
  const poses=unpackPoses(await unpack('poses-'+c.seed)), samples=await unpack('camera-'+c.seed);
  c.tracks.forEach((t,i)=>{t.poses=poses[i];t.samples=samples[i]});
}
const recorded=variants(original.sweep,original.cases,false);
const streamed=variants(expanded.sweep,expanded.cases,true);
assert.equal(streamed.size,35);
for(const [mm,band] of Object.entries(expanded.sweep.bands)){
  band.poses=await unpack('poses-release-'+mm);
  band.samples=await unpack('camera-release-'+mm);
  for(const step of Object.keys(band.variants)){
    const key=mm+'-'+step;
    const c=streamed.get(key);
    hydrate(expanded.sweep,c,false,band.poses);
    hydrate(expanded.sweep,c,true,band.samples);
    assert.deepEqual(c,recorded.get(key),'Reconstructed track '+key);
  }
}
assert.deepEqual(expanded,original,'Split assets must recover the exact original evidence');
const browser=await chromium.launch({
  ...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{channel:'chrome'}),
  args:['--enable-unsafe-swiftshader']
});
const files=new Set(await readdir(root));
const bad=[],seen=[];
const context=await browser.newContext({
  locale:'en-US',viewport:{width:1440,height:922},permissions:['clipboard-read','clipboard-write']
});
context.setDefaultTimeout(10000);
let failOnce=assets['poses-1217'], delay;
context.on('page',p=>p.on('pageerror',e=>bad.push(e.message)));
await context.route('**/*',async route=>{
  const url=route.request().url(),name=url.slice(origin.length)||'index.html';
  if(!url.startsWith(origin)||!files.has(name)){bad.push(url);return route.abort()}
  seen.push(name);
  if(name===failOnce){failOnce=null;return route.abort()}
  if(name===assets['poses-1204'])await new Promise(resolve=>{delay=resolve});
  if(name===assets.hand)await new Promise(resolve=>setTimeout(resolve,450));
  return route.fulfill({path:join(root,name)});
});
const shot=async(p,name)=>{
  if(process.env.SHOTS)await p.screenshot({path:join(process.env.SHOTS,name+'.png'),fullPage:true});
};
const ready=p=>p.waitForFunction(()=>!document.body.hasAttribute('data-waiting') && document.querySelector('#loadStatus').hidden);
const share=async p=>{
  await p.click('#share');
  await p.waitForSelector('#message:visible');
  return p.evaluate(()=>navigator.clipboard.readText());
};
const visual=async p=>{
  const count=await p.locator('#surface').evaluate(surface=>{
    const c=document.createElement('canvas');
    c.width=240;c.height=160;
    const ctx=c.getContext('2d');
    ctx.drawImage(surface,0,0,240,160);
    const bytes=ctx.getImageData(0,0,240,160).data;
    let a=0,b=0,h=0;
    for(let i=0;i<bytes.length;i+=4){
      a+=bytes[i]>146&&bytes[i+1]<100;
      b+=bytes[i+1]>80&&bytes[i]<75;
      h=Math.imul(h^bytes[i],16777619);
    }
    return [a,b,h];
  });
  assert(count[0]>4&&count[1]>4,'Empty frame '+count);
  return count[2];
};
try{
  const p=await context.newPage();
  await p.goto(origin+'#lang=zh&mode=both');
  await p.waitForFunction(()=>document.querySelector('#poster').naturalWidth>0);
  await shot(p,'split-poster');
  await ready(p);
  const initial=await visual(p);
  await shot(p,'split-desktop');
  assert.deepEqual(seen.filter(n=>n.endsWith('.bin')).sort(),[assets.hand,assets.overview,assets['poses-1203']].sort());
  let first=0,compressed=0;
  for(const name of new Set(seen)){
    const file=join(root,name);
    const size=(await stat(file)).size;
    first+=size;
    compressed+=/\.(js|html)$/.test(name)?gzipSync(await readFile(file)).length:size;
  }
  assert(first<1000000);
  assert(compressed<380000);
  console.log('First view',first,'bytes, estimated',compressed,'bytes with gzip');
  assert(!seen.includes('robo-lab.zip'));
  await p.click('#repro');
  assert.match(await p.innerText('#saveLab'),/下载离线实验室/);
  assert.equal(await p.getAttribute('#saveLab','href'),'robo-lab.zip');
  // Chrome handles file downloads outside the mocked HTTPS route.
  const hash=await p.locator('#saveLab').evaluate(async link=>{
    if(!link.hasAttribute('download'))throw Error('Missing download attribute');
    const response=await fetch(link.href);
    if(!response.ok)throw Error('Offline ZIP unavailable');
    const digest=await crypto.subtle.digest('SHA-256',await response.arrayBuffer());
    return Array.from(new Uint8Array(digest));
  });
  assert.deepEqual(hash,Array.from(createHash('sha256').update(offline).digest()));
  await p.click('#dismiss');
  await p.click('#after');
  assert.notEqual(await visual(p),initial);
  await p.click('[data-case="1204"]');
  await p.waitForSelector('#loadStatus:visible');
  await p.click('[data-case="1217"]');
  await p.waitForSelector('#loadRetry:visible');
  assert.equal(await p.innerText('#loadRetry'),'重试');
  await p.click('#loadRetry');
  await ready(p);
  assert((await p.innerText('#seed')).includes('1217'));
  assert(delay);
  delay();
  await p.waitForTimeout(160);
  assert((await p.innerText('#seed')).includes('1217'));
  failOnce=assets.arm0;
  await p.click('[data-camera=wide]');
  await p.waitForSelector('#loadRetry:visible');
  assert((await p.innerText('#loadStatus')).includes('已显示简化网格'));
  await p.click('#after');
  await p.click('#in');
  const posed=await share(p);
  assert(posed.includes('f=48&view=wide')&&posed.includes('pose='));
  await p.click('#loadRetry');
  await ready(p);
  await visual(p);
  assert.equal(await share(p),posed);
  await shot(p,'split-wide');
  assert(seen.includes(assets.arm0)&&seen.includes(assets.arm7));
  await p.click('[data-camera=samples]');
  await ready(p);
  await p.waitForFunction(()=>[...document.querySelectorAll('#samples img')].every(i=>i.naturalWidth>0));
  await p.click('[data-case="1225"]');
  await ready(p);
  assert(seen.includes(assets['camera-1225'])&&!seen.includes(assets['poses-1225']));
  await p.click('[data-camera=detail]');
  await ready(p);
  assert(seen.includes(assets['poses-1225']));
  await p.click('[data-case="2025"]');
  await ready(p);
  await p.click('#results');
  assert.equal(await p.locator('#dots button').count(),100);
  await p.click('#scoreClose');
  await p.close();
  const copy=await context.newPage();
  await copy.addInitScript(()=>{window.DecompressionStream=undefined});
  await copy.goto(posed);
  await ready(copy);
  assert.equal(await share(copy),posed);
  await visual(copy);
  await copy.close();
  const lost=await context.newPage();
  await lost.goto(origin+'#seed=2025&f=117&mode=both&lang=en',{waitUntil:'domcontentloaded'});
  await lost.evaluate(()=>document.querySelector('#surface').dispatchEvent(new Event('webglcontextlost')));
  await ready(lost);
  await lost.waitForTimeout(550);
  assert(await lost.isVisible('#samples'));
  assert.equal(await lost.locator('#seek').inputValue(),'117');
  await lost.close();
  const during=await context.newPage();
  await during.goto(origin+'#seed=1225&f=19&lang=zh');
  await ready(during);
  await during.evaluate(()=>{
    document.querySelector('#surface').dispatchEvent(new Event('webglcontextlost'));
    document.querySelector('#after').click();
  });
  await ready(during);
  assert.equal(await during.locator('#seek').inputValue(),'20');
  assert(await during.isVisible('#samples'));
  await during.close();
  const early=await context.newPage();
  let allowEngine;
  const block=new Promise(resolve=>{allowEngine=resolve});
  await early.route('**/viewer-*.js',async route=>{
    await block;
    return route.fallback();
  });
  await early.goto(origin+'#lang=zh&seed=2025&panel=changes',{waitUntil:'domcontentloaded'});
  await early.waitForSelector('#changes[open]');
  assert(await early.isVisible('#preview'));
  await early.click('#patch .add button');
  assert.equal(await early.innerText('#pendingTime'),'将跳转至 5.25 s');
  assert.equal(await early.innerText('#stillTime'),'5.85 s');
  await early.click('#results');
  assert.equal(await early.locator('#dots button').count(),100);
  await early.click('#scoreClose');
  await early.click('#language');
  await early.waitForFunction(()=>document.querySelector('#poster').naturalWidth>0);
  assert.equal(await early.innerText('#earlyChanges'),'Compare code');
  assert.equal(await early.innerText('#pendingTime'),'Queued for 5.25 s');
  assert.equal(await early.innerText('#loadStatus span'),'Loading replay…');
  await shot(early,'early-preview');
  await early.setViewportSize({width:320,height:710});
  await shot(early,'early-mobile');
  assert(await early.evaluate(()=>document.documentElement.scrollWidth===innerWidth));
  await early.click('#earlyChanges');
  allowEngine();
  await ready(early);
  assert(await early.isVisible('#changes'));
  await early.click('#changeClose');
  assert.equal(await early.locator('#seek').inputValue(),'105');
  await visual(early);
  await early.close();
  const changing=await context.newPage();
  let unblock;
  const blocked=new Promise(resolve=>{unblock=resolve});
  await changing.route('**/viewer-*.js',async route=>{await blocked;return route.fallback()});
  await changing.goto(origin+'#lang=en&seed=1203',{waitUntil:'domcontentloaded'});
  const before=await changing.getAttribute('#poster','src');
  await changing.click('#tune');
  await changing.click('#tryRecipe');
  assert.notEqual(await changing.getAttribute('#poster','src'),before);
  assert((await changing.innerText('#previewTitle')).includes('29 mm'));
  await changing.click('#tune');
  await changing.click('#grid [data-recipe="27-3"]');
  await changing.click('#tuneCode');
  unblock();
  await ready(changing);
  assert((await changing.innerText('#patch')).includes('0.027'));
  await changing.click('#changeClose');
  assert.equal(await changing.innerText('.track[data-side="1"] .status'),'Failed');
  await changing.close();
  const broken=await context.newPage();
  await broken.route('**/viewer-*.js',r=>r.abort());
  await broken.goto(origin+'#lang=zh&seed=2025&panel=scores');
  await ready(broken);
  assert(await broken.isVisible('#scores'));
  await broken.click('#scoreClose');
  assert(await broken.isVisible('#samples'));
  assert(await broken.isDisabled('[data-camera=wide]'));
  await broken.close();
  const mobile=await context.newPage({viewport:{width:390,height:844}});
  await mobile.setViewportSize({width:390,height:844});
  await mobile.goto(origin+'#seed=2025&f=117&mode=both&lang=en');
  await ready(mobile);
  await visual(mobile);
  await shot(mobile,'split-mobile');
  assert.equal(await mobile.locator('#seek').inputValue(),'117');
  await mobile.click('#compareCode');
  await mobile.click('#patch .add button');
  assert.equal(await mobile.locator('#seek').inputValue(),'105');
  await mobile.close();
  const deep=await context.newPage();
  await deep.goto(origin+'#seed=2025&mode=both&lang=zh&panel=changes');
  await ready(deep);
  assert.equal(await deep.innerText('#changeTitle'),'对比代码');
  await deep.click('#patch .remove button');
  assert.equal(await deep.locator('#seek').inputValue(),'104');
  await deep.close();
  const noGL=await context.newPage();
  await noGL.addInitScript(()=>{
    const get=HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext=function(type,...args){
      return type==='webgl2'?null:get.call(this,type,...args);
    };
  });
  await noGL.goto(origin+'#seed=1203&lang=en');
  await ready(noGL);
  assert(await noGL.isVisible('#samples'));
  assert(await noGL.isDisabled('[data-camera=wide]'));
  assert(seen.includes(assets['camera-1203']));
  const grid=await context.newPage();
  await grid.goto(origin+'#seed=2025&panel=tune&lang=en&mode=both');
  await ready(grid);
  await grid.waitForSelector('#tuning:visible');
  assert.equal(await grid.locator('#grid button').count(),35);
  assert(!seen.includes(assets['poses-release-29']));
  failOnce=assets['poses-release-29'];
  await grid.click('#tryRecipe');
  await grid.waitForSelector('#loadRetry:visible');
  await grid.click('#loadRetry');
  await ready(grid);
  await visual(grid);
  assert.equal(await grid.inputValue('#seek'),'104');
  assert((await share(grid)).includes('mm=29&steps=4'));
  await grid.click('[data-camera=samples]');
  await ready(grid);
  await grid.click('#jumps button:last-child');
  for(const key of ['29-4','28-4','30-5','24-3','27-3']){
    await grid.click('#tune');
    await grid.click('#grid button[data-recipe="'+key+'"]');
    await grid.click('#tryRecipe');
    await ready(grid);
    await grid.click('#jumps button:last-child');
    const [i,v]=recorded.get(key).tracks[1].samples.at(-1);
    const state=await grid.locator('#samples img').last().evaluate(img=>[Number(img.dataset.sample),img.src.split(',')[1]]);
    assert.deepEqual(state,[i,v],key);
  }
  await grid.click('#tune');
  await grid.click('#newScores');
  assert((await grid.innerText('#chosenSeed')).includes('2297'));
  await grid.click('#inspectLayout');
  await ready(grid);
  await grid.click('#depth');
  await grid.click('[data-filter="1"]');
  assert((await grid.innerText('#readings')).includes('42.316'));
  await grid.close();
  const safe=await context.newPage();
  await safe.goto(origin+'#seed=2025&mm=__proto__&steps=4&lang=zh');
  await ready(safe);
  assert.equal(await safe.innerText('#question'),'降低 6 毫米有何不同？');
  await safe.goto(origin+'#seed=2025&mm=29&steps=4&lang=zh&panel=changes');
  await safe.reload();
  await ready(safe);
  assert((await safe.innerText('#patch')).includes('0.029'));
  await safe.close();
  assert.deepEqual(bad,[]);
  console.log('Exact data reconstruction, preview, retry, pose, races, script failure, cameras, 3D and fallbacks passed');
}finally{
  if(bad.length)console.error(bad);
  await browser.close();
}
