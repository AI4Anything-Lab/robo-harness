// Derive a static, progressively loaded site from a reviewed standalone replay.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {dirname, resolve, join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {gzipSync, gunzipSync} from 'node:zlib';
import {chromium} from 'playwright-core';
import {unzipSync,zipSync} from 'fflate';
import {MeshoptSimplifier} from 'meshoptimizer';
import {story,tr} from './words.js';
import {player} from './build.js';

const [, , input, output]=process.argv;
if(!input || !output) throw Error('Pass the standalone HTML and a new output directory');
const base=new URL('../../vibe/cli/robo/',import.meta.url);
const html=await readFile(input,'utf8');
const bundle=gunzipSync(await readFile(new URL('orbit.js.gz',base))).toString();
const template=await readFile(new URL('orbit.html',base),'utf8');
const [prefix,suffix]=template.replace('<!--ROBO_SCRIPT-->',()=>bundle).split('<!--ROBODATA-->');
assert(html.startsWith(prefix) && html.endsWith(suffix),'Rebuild the reviewed offline lab before publishing');
const data=JSON.parse(html.slice(prefix.length,-suffix.length));
assert(data.curated && data.benchmark && data.version===1);
// Reuse the reviewed ZIP when present. An HTML-only build can still run.
const page=Buffer.from(html);
const offline=await readFile(join(dirname(input),'robo-lab.zip')).catch(error=>{
  if(error.code!=='ENOENT')throw error;
  return zipSync({'robo-lab.html':page},{mtime:new Date(1980,0,1)});
});
const contents=unzipSync(offline);
assert.deepEqual(Object.keys(contents),['robo-lab.html']);
assert(page.equals(contents['robo-lab.html']),'Offline ZIP and input HTML differ');
await mkdir(output);
async function save(name,bytes){
  await writeFile(join(output,name),bytes,{flag:'wx'});
}
function fingerprint(bytes){
  return createHash('sha256').update(bytes).digest('hex').slice(0,16);
}
assert(bundle===(await player())['main.js'],'Rebuild the player before publishing');
await save('robo-lab.zip',offline);
const files=await player(true);
const viewer=Object.keys(files).find(name=>name.startsWith('viewer-'));
assert(viewer&&files['main.js']&&Object.keys(files).length===2);
await save(viewer,files[viewer]);
const assets={};
async function pack(key,value){
  const json=JSON.stringify(value);
  const bytes=gzipSync(json,{level:9});
  const file=fingerprint(bytes)+'.bin';
  assert.equal(gunzipSync(bytes).toString(),json);
  if(!Object.values(assets).includes(file))await save(file,bytes);
  assets[key]=file;
}
const posters={};
const browser=await chromium.launch({
  ...(process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {channel:'chrome'}),
  args:['--enable-unsafe-swiftshader']
});
try{
  const p=await browser.newPage({viewport:{width:1350,height:855},locale:'en-US'});
  await p.goto(pathToFileURL(resolve(input)).href+'#mode=both&lang=en');
  await p.waitForSelector('#surface:visible');
  for(const c of data.cases){
    await p.click('[data-case="'+c.seed+'"]');
    const image=await p.locator('#surface').evaluate(canvas=>canvas.toDataURL('image/webp',.72));
    const bytes=Buffer.from(image.split(',')[1],'base64');
    assert(bytes.length>1500 && bytes.toString('ascii',8,12)==='WEBP','No rendered preview');
    const photo='preview-'+fingerprint(bytes)+'.webp';
    await save(photo,bytes);
    const title=[0,1].map(lang=>story(c.seed,lang)[1]);
    const labels=[0,1].map(lang=>c.files.map(name=>tr(name||'saved',lang)));
    const stamp=(Number(await p.inputValue('#seek'))/20).toFixed(2);
    posters[c.seed]={photo,title,labels,stamp};
    // XOR successive frames byte-for-byte. Identical pose components become zeroes.
    const stride=data.geometry.bodies.length*7*Float32Array.BYTES_PER_ELEMENT;
    const frames=c.tracks.map(t=>{
      const bytes=Buffer.from(t.poses,'base64');
      assert.equal(bytes.length%stride,0);
      for(let i=bytes.length-1;i>=stride;i--)bytes[i]^=bytes[i-stride];
      return bytes.toString('base64');
    });
    await pack('poses-'+c.seed,{stride,frames});
    await pack('camera-'+c.seed,c.tracks.map(t=>t.samples));
    for(const track of c.tracks){
      delete track.poses;
      delete track.samples;
    }
  }
}finally{await browser.close()}
// Keep all verdicts and exact policy text accessible before the 3D module arrives.
for(const [height,band] of Object.entries(data.sweep.bands)){
  await pack('poses-release-'+height,band.poses);
  await pack('camera-release-'+height,band.samples);
  delete band.poses;
  delete band.samples;
}
const {sweep,cases,benchmark}=data;
data.packed=gzipSync(JSON.stringify({sweep,cases,benchmark}),{level:9}).toString('base64');
delete data.sweep;
delete data.cases;
delete data.benchmark;
const meshes=data.geometry.meshes;
assert.equal(data.geometry.bodies[8],'gripper0_right_right_gripper');
// Keep a complete silhouette around the high-resolution hand on narrow displays.
// Only the visual arm meshes are simplified. The pose arrays never change.
await MeshoptSimplifier.ready;
function overview(item){
  const pointBytes=Buffer.from(item.points,'base64');
  const indexBytes=Buffer.from(item.faces,'base64');
  const points=new Int16Array(pointBytes.buffer,pointBytes.byteOffset,pointBytes.length/2);
  const indices=new Uint16Array(indexBytes.buffer,indexBytes.byteOffset,indexBytes.length/2);
  const target=3*Math.max(12,Math.ceil(indices.length/90));
  const [faces]=MeshoptSimplifier.simplify(Uint32Array.from(indices),Float32Array.from(points),3,target,.08);
  const [remap,n]=MeshoptSimplifier.compactMesh(faces);
  const vertices=new Int16Array(3*n);
  remap.forEach((next,i)=>{
    if(next<n)vertices.set(points.subarray(3*i,3*i+3),3*next);
  });
  return {...item,points:Buffer.from(vertices.buffer).toString('base64'),faces:Buffer.from(Uint16Array.from(faces).buffer).toString('base64')};
}
await pack('overview',meshes.filter(m=>m.link<8).map(overview));
await pack('hand',meshes.filter(m=>m.link>=8));
for(let link=0;link<8;link++)await pack('arm'+link,meshes.filter(m=>m.link===link));
data.geometry.meshes=[];
data.assets=assets;
const website='https://ai4anything-lab.github.io/robo-showcase/lab/';
const head=`<link rel="canonical" href="${website}">
<link rel="modulepreload" href="${viewer}">
<meta property="og:type" content="website">
<meta property="og:title" content="Robo Stack Lab · Replay robot policies in 3D">
<meta property="og:description" content="Why did the gripper miss? Compare two simulated Panda arms, inspect their Python policies and compare 35 release settings.">
<meta property="og:url" content="${website}">
<meta property="og:image" content="${website}social.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Two grippers on the same layout. One holds a red cube and the other is empty.">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="Robo Stack Lab · Replay robot policies in 3D">
<meta name="twitter:description" content="Why did the gripper miss? Compare two simulated Panda arms, inspect their Python policies and compare 35 release settings.">
<meta name="twitter:image" content="${website}social.jpg">`;
const preview=`<section id="preview">
  <div><b>Robo · Stack Lab</b><small id="caseNumber"></small></div>
  <div class="previewHead"><h2 id="previewTitle"></h2><button id="earlyChanges"><span data-text="compareCode"></span></button></div>
  <figure><img id="poster" alt="" fetchpriority="high" width="1005" height="523"><b id="leftName"></b><b id="rightName"></b></figure>
  <div class="preActions"><a id="skipToCode" href="https://github.com/AI4Anything-Lab/robo-harness">GitHub ↗</a>
  <small id="stillTime"></small><small id="pendingTime" role="status"></small>
  <a id="offline" href="robo-lab.zip" download>Offline ZIP ↗</a></div>
  <p id="previewNote"></p>
</section>
<div id="loadStatus" role="status"><span>Loading replay…</span><button id="loadRetry" onclick="location.reload()" hidden>Retry</button></div>
<script>
(()=>{
  const $=id=>document.getElementById(id), params=new URLSearchParams(location.hash.slice(1));
  const lang=+(params.has('lang')?params.get('lang')==='zh':navigator.language.startsWith('zh'));
  const posters=${JSON.stringify(posters)};
  const id=Object.hasOwn(posters,params.get('seed'))?params.get('seed'):'1203';
  const item=posters[id];
  const assets=${JSON.stringify(assets)};
  const first=params.get('view')==='samples'||!window.WebGL2RenderingContext?
    ['camera-'+id]:['poses-'+id,'hand','overview'];
  document.documentElement.lang=lang?'zh-CN':'en';
  $('caseNumber').textContent=(lang?'种子 ':'Seed ')+id;
  $('previewTitle').textContent=item.title[lang];
  $('poster').src=item.photo;
  document.addEventListener('layout-preview',event=>{
    const next=posters[event.detail];
    if(!next)return;
    if($('poster').getAttribute('src')!==next.photo)$('poster').src=next.photo;
    $('stillTime').textContent=next.stamp+' s';
  });
  $('poster').alt=item.title[lang];
  $('stillTime').textContent=item.stamp+' s';
  for(const key of first){
    const link=document.createElement('link');
    link.rel='preload';
    link.as='fetch';
    link.crossOrigin='anonymous';
    link.href=assets[key];
    document.head.append(link);
  }
  $('leftName').textContent='A · '+item.labels[lang][0];
  $('rightName').textContent='B · '+item.labels[lang][1];
  if(lang){
    $('offline').textContent='离线包 ↗';
    $('loadStatus').querySelector('span').textContent='正在加载回放…';
    $('loadRetry').textContent='重试';
  }
  function failed(){
    $('loadStatus').querySelector('span').textContent=lang?'回放加载失败':'Could not load replay';
    $('loadRetry').hidden=false;
  }
  window.addEventListener('error',event=>{
    if(event.target?.id==='viewerCode'||(event.error&&!$('preview').hidden))failed();
  },true);
  window.addEventListener('unhandledrejection',()=>{if(!$('preview').hidden)failed()});
  setTimeout(()=>{if(!$('preview').hidden)$('loadRetry').hidden=false},20000);
})();
</script>`;
const css=`
#saveLab{display:inline-flex;gap:5px;align-items:center;margin-top:10px;color:var(--green);font-size:13px;text-decoration:underline;text-underline-offset:3px}
#saveLab svg{width:16px;height:16px}
#labLinks{display:flex;align-items:center;flex-wrap:wrap;column-gap:20px}
html[lang="zh-CN"] #saveLab [lang="en"],html:not([lang="zh-CN"]) #saveLab [lang="zh-CN"]{display:none}
body[data-waiting]>:not(#preview,#loadStatus,script,dialog,header){display:none}
body[data-waiting]:not([data-interactive]) header,body:not([data-interactive]) #earlyChanges{display:none}
body[data-interactive] #preview>div:first-child>b,body[data-interactive] #skipToCode{display:none}
body[data-waiting] header{position:absolute;top:0;left:0;right:0}
body[data-waiting][data-interactive] #preview{padding-top:76px}
#earlyChanges{color:var(--green);min-height:34px;font-size:13px;gap:6px}
#earlyChanges svg{width:16px}
#preview .previewHead{gap:4px 12px;flex-wrap:wrap;margin-bottom:8px}
#preview{max-width:1040px;margin:0 auto;padding:28px 20px 80px}
#preview>div{display:flex;align-items:center;justify-content:space-between}
#preview>div>b{font-size:19px}
#preview h2{font-size:21px;line-height:1.3;margin:14px 0}
#preview figure{position:relative;background:#d6dedd;margin:0}
#poster{width:100%;height:auto;display:block}
#preview figure b{position:absolute;top:10px;background:#fff;padding:6px 8px;font-size:13px;border-radius:4px}
#leftName{left:10px}#rightName{left:calc(50% + 10px)}
#preview figure:after{content:'';position:absolute;top:0;bottom:0;left:50%;border-left:1px solid white}
#preview .preActions{margin-top:12px;color:var(--green);flex-wrap:wrap;gap:6px 12px}
#previewNote{margin-top:16px;color:var(--muted);line-height:1.6}
#stillTime:before{content:'Preview · '}
html[lang=zh-CN] #stillTime:before{content:'预览 · '}
#pendingTime{margin-right:auto;color:var(--green)}
#pendingTime:empty{display:none}
#loadStatus{display:flex;gap:14px;align-items:center;position:fixed;z-index:10;bottom:16px;left:50%;transform:translateX(-50%);padding:10px 14px;background:var(--ink);color:white;border-radius:5px;font-size:13px;white-space:nowrap}
#loadRetry{color:#a6f4d4;text-decoration:underline}
#loadRetry:hover{background:none}
@media(max-width:500px){#preview{padding:16px 8px}#preview figure b{font-size:11px;padding:4px}#preview h2{font-size:18px}}
`;
const icon=template.match(/id="download"[^>]*>(<svg.*?<\/svg>)/)[1];
const size=(offline.length/1048576).toFixed(1)+' MiB';
const saveLab=`<a id="saveLab" href="robo-lab.zip" download>${icon}<span lang="en">Download offline lab</span><span lang="zh-CN">下载离线实验室</span> · ${size}</a>`;
const site=template
  .replace(/<a id="checkout"[^>]*><\/a>/,link=>`<div id="labLinks">${link}${saveLab}</div>`)
  .replace("img-src data: blob:","connect-src 'self'; img-src 'self' data: blob:")
  .replace("script-src 'unsafe-inline'","script-src 'self' 'unsafe-inline'")
  .replace('<title>',head+'\n<title>')
  .replace('</style>',css+'</style>')
  .replace('<body>',()=>'<body data-waiting>\n'+preview)
  .replace('<!--ROBODATA-->',()=>JSON.stringify(data).replaceAll('<','\\u003c'))
  .replace('<script><!--ROBO_SCRIPT--></script>',()=>'<script id="viewerCode" type="module">'+files['main.js']+'</script>');
await save('index.html',site);
console.log('index',Buffer.byteLength(site),'compressed',gzipSync(site).length,'resources',Object.keys(assets).length);
