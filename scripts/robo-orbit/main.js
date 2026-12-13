import {tr,story} from './words.js';
import {createLoader,localizeStatus,unpackStudy} from './web.js';
import {showBand} from './band.js';
import {commandFor,createExperiment,cycles as finalFrame,recipeKey,stable,variants} from './release.js';
import {createComparison} from './changes.js';

const $=id=>document.getElementById(id);
const all=s=>[...document.querySelectorAll(s)];
const data=unpackStudy(JSON.parse($('data').textContent));
const cases=data.cases;
const icons={play:'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z"/></svg>',pause:'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="14" y="3" width="5" height="18" rx="1"/><rect x="5" y="3" width="5" height="18" rx="1"/></svg>',passed:'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/></svg>',failed:'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/></svg>',unknown:'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>',error:'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>',max:'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/><path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/></svg>',min:'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3v3a2 2 0 0 1-2 2H3"/><path d="M21 8h-3a2 2 0 0 1-2-2V3"/><path d="M3 16h3a2 2 0 0 1 2 2v3"/><path d="M16 21v-3a2 2 0 0 1 2-2h3"/></svg>'};
const hosted=/^https?:$/.test(location.protocol);
let waiting=!!(hosted&&data.assets);
const recipes=variants(data.sweep,cases,waiting);
const initial=new URLSearchParams(location.hash.slice(1)||document.documentElement.dataset.view);
// Save the original, self-contained file without transient UI state or paths.
const original=hosted?null:document.documentElement.cloneNode(true);
const narrow=matchMedia('(max-width:640px)');
let lang=+(initial.has('lang')?initial.get('lang')==='zh':navigator.language.startsWith('zh'));
let current, frame, last, jumps=[], mode=narrow.matches?'b':'both', camera='detail', scene;
let animation=null, startTime, startFrame, selected, noticeTimer;
const t=key=>tr(key,lang);
const activeTracks=()=>mode==='both'?[0,1]:[mode==='a'?0:1];
const limit=(v,min,max)=>Math.min(Math.max(v,min),max);
const sampleAt=(track,n)=>track.samples.findLast(([idx])=>idx<=n)||track.samples[0];
function shownFrame(track){
  const at=Math.min(frame,finalFrame(track));
  return !waiting&&camera==='samples'?sampleAt(track,at)[0]:at;
}
const seconds=n=>(n/20).toFixed(2);
const moment=(track,n)=>track.actions.find(a=>n<=a.end)||track.actions.at(-1);
const word=(key,value)=>key+' '+value;
function label(i){
  if(current.release){
    const {mm,steps}=i?current.release:{mm:30,steps:5};
    return mm+' mm · '+steps+' '+t('stepUnit');
  }
  return t(current.files ? current.files[i]||'saved' : i?'candidate':'baseline');
}

function tooltip(el,key){
  const name=t(key);
  el.title=name;
  el.setAttribute('aria-label',name);
}
function el(parent,tag,value,cls){
  const element=document.createElement(tag);
  if(value!=null)element.textContent=value;
  if(cls)element.className=cls;
  parent.append(element);
  return element;
}
function reportStatus(track){
  if(track.error)return 'error';
  return ['passed','failed'].includes(track.verification)?track.verification:'unknown';
}
function setStatus(node,verdict){
  node.dataset.verdict=verdict;
  node.innerHTML=icons[verdict];
  el(node,'span',t(verdict));
}
function notice(text){
  clearTimeout(noticeTimer);
  $('message').hidden=false;
  $('message').textContent=text;
  noticeTimer=setTimeout(()=>$('message').hidden=true,3000);
}
function markGroup(group,key,value){
  all('#'+group+' button').forEach(b=>b.setAttribute('aria-pressed',b.dataset[key]===value));
}
function localize(){
  document.documentElement.lang=lang?'zh-CN':'en';
  localizeStatus(lang);
  document.title='Robo · '+t('lab')+' · '+current.seed;
  for(const node of all('[data-text]'))node.textContent=t(node.dataset.text);
  for(const node of all('[data-tip]'))tooltip(node,node.dataset.tip);
  $('language').querySelector('span').textContent=t('language');
  $('results').hidden=!data.benchmark;
  $('tune').hidden=!data.sweep;
  $('tuneHere').hidden=!data.sweep||current.seed!==data.sweep.seed;
  $('depth').hidden=!current.cloud;
  if(!hosted){
    $('share').querySelector('span').textContent=t('saveView');
    tooltip($('share'),'saveTip');
  }
  $('cases').replaceChildren();
  $('cases').hidden=cases.length<2;
  for (const c of cases) {
    const b=el($('cases'),'button',data.curated?story(c.seed,lang)?.[0]:t('pair'));
    el(b,'small',c.seed);
    b.dataset.case=c.seed;
    b.setAttribute('aria-pressed',c.seed===current.seed);
    b.onclick=()=>changeView(c,camera,()=>selectCase(c));
  }
  const copy=data.curated ? story(current.seed,lang) : null;
  if(waiting){
    document.dispatchEvent(new CustomEvent('layout-preview',{detail:current.seed}));
    $('previewTitle').textContent=current.grid?t('tunedTitle')+' · '+label(1):copy[1];
    $('previewNote').textContent=current.grid?t('referencePreview'):copy[2];
    $('poster').alt=copy[1];
    $('caseNumber').textContent=t('seed')+' '+current.seed;
    $('leftName').textContent='A · '+label(0);
    $('rightName').textContent='B · '+(current.grid?t('gentle'):label(1));
    if(current.grid){
      $('leftName').textContent='A · '+t('axis');
      $('rightName').textContent='B · 24 mm · 5 '+t('stepUnit');
    }
    $('offline').textContent=lang?'离线包 ↗':'Offline ZIP ↗';
    if(current.grid||$('pendingTime').textContent)queueTime();
  }
  $('seed').textContent=word(t('seed'),current.seed)+'  /  '+t('matched');
  $('question').textContent=copy?.[1]||t('pair');
  $('desc').textContent=copy?.[2]||t('note');
  if(current.release){
    const [a,b]=current.tracks;
    $('question').textContent=t('tunedTitle');
    const counts=track=>track.error?'–':finalFrame(track);
    $('desc').textContent=[t('cycles')+'  '+counts(a)+' → '+counts(b),
      t('stable')+'  '+(stable(a)??'–')+' → '+(stable(b)??'–')].join('   ·   ')+'  '+t('threshold');
  }
  $('meta').textContent=t('replay')+' · MuJoCo '+data.mujoco+' · 20 Hz · '+t('zero');
  $('jumps').replaceChildren();
  for(const [name,n] of jumps){
    const b=el($('jumps'),'button',t(name));
    b.title=seconds(n)+' s';
    b.onclick=()=>seek(n);
  }
  current.tracks.forEach((track,i)=>{
    for(const name of all('[data-side="'+i+'"] .name'))name.textContent=label(i);
    const panel=all('.track')[i];
    const q=name=>panel.querySelector('.'+name);
    setStatus(q('status'),reportStatus(track));
    const targets=track.actions.filter(a=>a.reached!=null);
    q('motions').textContent=targets.length ? targets.filter(a=>a.reached).length+' / '+targets.length : '—';
    const stable=track.details?.find(d=>d.name==='stable_stack');
    const failed=targets.find(a=>a.reached===false);
    q('check-label').textContent=t(failed?.error!=null?'axisError':stable?'stable':'status');
    q('check').textContent=failed?.error!=null ? failed.error.toFixed(2)+' mm' : stable ? stable.cycles+' / 20' : t('unknown');
    q('code').onclick=()=>openSource(i);
  });
  setPlaying(false);
}
function selectCase(c,stamp=null) {
  for(const modal of all('#source[open],#details[open],#changes[open]'))modal.close();
  current=c;
  last=Math.max(...c.tracks.map(finalFrame));
  $('seek').max=last;
  $('play').disabled=$('seek').disabled=$('speed').disabled=last===0;
  const reference=(c.tracks[1].actions.length?c.tracks[1]:c.tracks[0]).actions;
  const firstClose=reference.findIndex(a=>a.name==='gripper_close');
  const release=reference.findLastIndex(a=>a.name==='gripper_open');
  jumps=[['first',0]];
  if(firstClose>0) jumps.push(['descent',reference[firstClose-1].end]);
  if(firstClose>=0) jumps.push(['grasp',reference[firstClose].end]);
  if(firstClose>=0 && reference[firstClose+1]?.name==='move_to')jumps.push(['lift',reference[firstClose+1].end]);
  if(release>firstClose && release>0)jumps.push(['release',reference[release].end]);
  jumps.push(['finish',last]);
  jumps=jumps.filter(([,n],j)=>!j || n>jumps[j-1][1]);
  const featured=data.curated ? ({1203:88,1204:70,1217:47,1225:last,2025:117,2297:90})[c.seed] : null;
  frame=limit(stamp??featured??jumps.find(([key])=>key==='lift')?.[1]??last,0,last);
  localize();
  draw();
}
function draw() {
  if(waiting)return;
  const tracks=current.tracks;
  const visible=activeTracks();
  const frames=tracks.map(shownFrame);
  const samples=camera==='samples';
  $('surface').hidden=$('tools').hidden=samples;
  $('samples').hidden=!samples;
  $('overlay').dataset.count=visible.length;
  $('seek').value=frame;
  $('bar').style.width=(last?frame/last*100:0)+'%';
  $('clock').textContent=seconds(frame)+' / '+seconds(last)+' s';
  $('prev').disabled=frame<=0;
  $('after').disabled=frame>=last;
  for(const [j,b] of [...$('jumps').children].entries()) {
    b.setAttribute('aria-pressed',j===jumps.findLastIndex(([,n])=>n<=frame));
  }
  markGroup('modes','mode',mode);
  markGroup('cameras','camera',camera);
  tracks.forEach((track,i)=>{
    const f=frames[i],a=moment(track,f),j=track.actions.indexOf(a);
    const overlay=$('overlay').children[i], img=$('samples').children[i], panel=all('.track')[i];
    overlay.hidden=img.hidden=!visible.includes(i);
    const lastStep=f===finalFrame(track);
    const event=a?String(j+1).padStart(2,'0')+'  '+t(a.name):t('noAction');
    if(samples){
      const [sample,image]=sampleAt(track,f);
      if(visible.includes(i) && (img.dataset.sample!==String(sample)||img.dataset.seed!==String(current.seed)||img.dataset.frameSource!==recipeKey(current))){
        img.dataset.sample=sample;
        img.dataset.seed=current.seed;
        img.dataset.frameSource=recipeKey(current);
        img.src='data:image/webp;base64,'+image;
      }
      overlay.querySelector('.caption').textContent=t('camera')+' · '+seconds(sample)+' s';
    }else{
      overlay.querySelector('.caption').textContent=(a&&camera==='top'?t('fingers'):event)+' · '+seconds(f)+' s';
    }
    panel.querySelector('.move').textContent=event;
    panel.querySelector('.time').textContent=seconds(f)+' s';
    const line=a?(track.policies[a.policy]?.source?.split('\n')[a.line-1]?.trim()||a.name):t('viewCode');
    const code=panel.querySelector('.code');
    code.querySelector('code').textContent=a?'L'+a.line+'  '+line:line;
    code.title=line;
    code.setAttribute('aria-label',t('viewCode')+' '+label(i)+(a?' L'+a.line:''));
    overlay.dataset.frame=f;
    overlay.dataset.held=lastStep;
  });
  if(!samples)scene.show(current,frames,visible);
}
function setPlaying(playing){
  if(animation!==null)cancelAnimationFrame(animation);
  animation=null;
  if(playing){
    if(frame===last){frame=0;draw()}
    startFrame=frame;
    startTime=performance.now();
    animation=requestAnimationFrame(tick);
  }
  const key=playing?'pause':'play';
  $('play').innerHTML=icons[key];
  tooltip($('play'),key);
}
function tick(now){
  const index=limit(startFrame+Math.floor((now-startTime)*.02*Number($('speed').value)),0,last);
  if(index!==frame){frame=index;draw()}
  if(frame===last)setPlaying(false);
  else animation=requestAnimationFrame(tick);
}
function seek(n){
  setPlaying(false);
  frame=limit(n,0,last);
  draw();
}
function queueTime(){
  $('pendingTime').textContent=(lang?'将跳转至 ':'Queued for ')+seconds(frame)+' s';
}
const showChanges=createComparison({t,seconds,seek:n=>{
  mode='both';
  seek(n);
  if(waiting)queueTime();
  else $('viewer').scrollIntoView({block:'nearest'});
}});
$('compareCode').onclick=()=>{
  setPlaying(false);
  const indices=current.tracks.map(track=>moment(track,shownFrame(track))?.policy??0);
  showChanges(current.tracks,indices,[label(0),label(1)]);
};
function openSource(i){
  setPlaying(false);
  selected=current.tracks[i];
  const a=moment(selected,shownFrame(selected));
  $('files').replaceChildren();
  selected.policies.forEach((p,j)=>$('files').add(new Option(t('policy')+' '+(j+1),j)));
  $('files').selectedIndex=a?.policy??0;
  $('codeTitle').textContent=label(i);
  $('source').showModal();
  showCode();
}
function showCode(){
  const idx=$('files').selectedIndex;
  const a=moment(selected,shownFrame(selected));
  const file=selected.policies[idx];
  $('code').replaceChildren();
  file.source.split('\n').forEach((s,j)=>{
    const line=el($('code'),'div');
    el(line,'span',j+1);
    line.append(s);
    if(a?.policy===idx&&j+1===a.line)line.className='active';
  });
  $('digest').textContent='SHA-256  '+file.hash;
  const match=$('code').querySelector('.active');
  $('code').scrollTop=match?match.offsetTop-$('code').offsetTop-$('code').clientHeight/2:0;
}
$('files').onchange=showCode;
$('download').onclick=()=>{
  const idx=$('files').selectedIndex;
  const url=URL.createObjectURL(new Blob([selected.policies[idx].source],{type:'text/plain'}));
  const a=document.createElement('a');
  a.href=url;
  a.download='stack-'+current.seed+'-'+(current.tracks.indexOf(selected)?'b':'a')+'-'+(idx+1)+'.py.txt';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
};
$('close').onclick=()=>$('source').close();
$('dismiss').onclick=()=>$('details').close();
function command(){return commandFor(current)}
function details(){
  setPlaying(false);
  $('cmd').textContent=command();
  $('checkout').href=$('repo').href;
  $('disclosure').textContent=t(data.curated||current.release?'originals':'local');
  $('copied').textContent='';
  const facts=$('facts');
  facts.replaceChildren();
  el(facts,'p',t('scope'));
  el(facts,'p',t('verdict')+' · '+t(current.verdict));
  el(facts,'p',t('required'));
  el(facts,'div',[data.source,'MuJoCo '+data.mujoco,'Robosuite '+data.robosuite].join(' · '),'mono');
  el(facts,'div',t('start')+' · SHA-256  '+current.initial,'mono');
  for(const [i,track] of current.tracks.entries()) {
    el(facts,'h3',label(i));
    for(const p of track.policies)el(facts,'div','SHA-256  '+p.hash,'mono');
    if(track.error)el(facts,'p',track.error,'mono');
  }
  $('details').showModal();
}
async function copyText(value){
  try{await navigator.clipboard.writeText(value);return true}catch{
    const temp=el(document.querySelector('dialog[open]')||document.body,'textarea');
    temp.value=value;
    temp.style.position='fixed';
    temp.style.left='-100vw';
    temp.select();
    try{return document.execCommand('copy')}catch{return false}finally{temp.remove()}
  }
}
$('copy').onclick=async()=>{$('copied').textContent=t(await copyText(command())?'copied':'failedCopy')};
$('info').onclick=$('repro').onclick=details;
const suites={};
for(const sets of [data.benchmark?.suites,data.sweep?.scores]){
  for(const [name,suite] of Object.entries(sets||{})){
    suites[name]??={first_seed:suite.first_seed,runs:{}};
    Object.assign(suites[name].runs,suite.runs);
  }
}
for(const b of all('[data-set]'))b.hidden=!suites[b.dataset.set];
let suiteName='stack100',policyName='axis',layoutIndex=25;
function scoreName(key){
  return t(key==='axis'?'axis5':key);
}
function scoreState(key){
  return t(key==='error'?'stopped':key);
}
function selectLayout(index){
  layoutIndex=index;
  const suite=suites[suiteName];
  const table=$('layout').tBodies[0];
  table.replaceChildren();
  $('chosenSeed').textContent=t('seed')+' '+(suite.first_seed+index);
  $('chosenPolicy').textContent=scoreName(policyName);
  const example=cases.find(c=>c.seed===suite.first_seed+index);
  $('inspectLayout').hidden=!example;
  $('inspectLayout').onclick=()=>{
    $('scores').close();
    const tuned=example.seed===data.sweep?.seed&&policyName==='selected';
    openPair(tuned?recipes.get(data.sweep.selected.join('-')):example,false);
  };
  markGroup('dots','index',String(index));
  for(const [key,run] of Object.entries(suite.runs)){
    const row=el(table,'tr');
    const r=run.results[index];
    el(row,'th',scoreName(key)).scope='row';
    el(row,'td',scoreState(r.status)).dataset.state=r.status;
    el(row,'td',r.stable_cycles??'–');
    el(row,'td',r.cycles??'–');
  }
}
function scores(){
  const suite=suites[suiteName];
  markGroup('sets','set',suiteName);
  const select=$('policyPick');
  const totals=$('totals').tBodies[0];
  select.replaceChildren();
  totals.replaceChildren();
  if(!suite.runs[policyName])policyName=suite.runs.axis?'axis':'selected';
  const recent=['stack-release100','stack-recovery100'].includes(suiteName)||['trim','selected'].includes(policyName);
  $('suiteNote').textContent=t(data.sweep?'newNote':'lowerNote');
  $('method').href=$('repo').href+'/blob/main/docs/'+(recent?'release-lab':'stack100')+'.md';
  const states=['passed','failed','error'];
  const marks=['✓','×','!'];
  $('key').replaceChildren();
  states.forEach((state,i)=>el($('key'),'span',marks[i]+' '+scoreState(state)));
  for(const [key,run] of Object.entries(suite.runs)){
    select.add(new Option(scoreName(key),key));
    const row=el(totals,'tr');
    const title=el(row,'th',scoreName(key));
    title.scope='row';
    const scale=el(title,'div',null,'scale');
    for(const state of states){
      const n=run.counts[state];
      el(row,'td',n).dataset.state=state;
      el(scale,'span').style.width=n+'%';
    }
  }
  select.value=policyName;
  $('dots').replaceChildren();
  suite.runs[policyName].results.forEach((r,i)=>{
    const b=el($('dots'),'button',marks[states.indexOf(r.status)]);
    b.title=t('seed')+' '+(suite.first_seed+i)+' · '+scoreState(r.status);
    b.setAttribute('aria-label',b.title);
    b.dataset.index=i;
    b.dataset.state=r.status;
    b.onclick=()=>selectLayout(i);
  });
  selectLayout(layoutIndex);
}
$('policyPick').onchange=e=>{policyName=e.target.value;scores()};
for(const b of all('[data-set]'))b.onclick=()=>{suiteName=b.dataset.set;scores()};
$('results').onclick=()=>{
  setPlaying(false);
  scores();
  $('scores').showModal();
};
$('scoreClose').onclick=()=>$('scores').close();
function releaseResults(){
  suiteName='stack-release100';
  policyName='selected';
  layoutIndex=97;
  $('results').click();
}
function openPair(pair,code){
  mode='both';
  const stamp=pair.grid?pair.tracks[1].actions.at(-3).end:null;
  const reveal=()=>{
    selectCase(pair,stamp);
    if(code)$('compareCode').click();
    else if(!waiting)$('viewer').scrollIntoView({block:'nearest'});
  };
  if(waiting){
    reveal();
    if(loader)changeView(pair,camera,start);
  }else changeView(pair,camera,reveal);
}
if(data.sweep){
  const open=createExperiment({$,t,entries:recipes,sweep:data.sweep,show:openPair,copy:copyText,results:releaseResults});
  $('tune').onclick=$('tuneHere').onclick=()=>{setPlaying(false);open(current)};
}
$('depth').onclick=()=>{
  setPlaying(false);
  showBand($,t,current.cloud);
  $('cloud').showModal();
};
$('cloudClose').onclick=()=>$('cloud').close();
$('cloudCode').onclick=()=>{$('cloud').close();$('compareCode').click()};
$('cloudReplay').onclick=()=>{$('cloud').close();mode='both';seek(0);if(!waiting){$('viewer').scrollIntoView({block:'nearest'});setPlaying(true)}else queueTime()};
$('share').onclick=async()=>{
  setPlaying(false);
  const hash=new URLSearchParams({seed:current.seed,f:frame,view:camera,mode,lang:lang?'zh':'en'});
  if(current.grid){
    hash.set('mm',current.release.mm);
    hash.set('steps',current.release.steps);
  }
  if(camera!=='samples')hash.set('pose',scene.pose());
  if(hosted){
    notice(t(await copyText(location.origin+location.pathname+'#'+hash)?'copied':'failedCopy'));
  }else{
    original.dataset.view=hash.toString();
    const url=URL.createObjectURL(new Blob(['<!doctype html>\n'+original.outerHTML],{type:'text/html'}));
    const a=document.createElement('a');
    a.href=url;
    a.download='robo-stack-'+current.seed+'-f'+frame+'.html';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
};
$('language').onclick=()=>{lang=1-lang;localize();draw()};
$('play').onclick=()=>setPlaying(animation===null);
$('prev').onclick=()=>seek(frame-1);
$('after').onclick=()=>seek(frame+1);
$('speed').onchange=()=>{if(animation!==null)setPlaying(true)};
$('seek').oninput=()=>seek(Number($('seek').value));
$('in').onclick=()=>scene.zoom(.8);
$('out').onclick=()=>scene.zoom(1.25);
$('reset').onclick=()=>scene.reset(camera);
$('full').hidden=!document.fullscreenEnabled;
$('full').onclick=async()=>{
  try{
    if(document.fullscreenElement)await document.exitFullscreen();
    else await $('viewer').requestFullscreen();
  }catch{notice(t('noFull'))}
};
document.addEventListener('fullscreenchange',()=>$('full').innerHTML=icons[document.fullscreenElement?'min':'max']);
document.addEventListener('keydown',e=>{
  if(waiting||!current||e.altKey||e.ctrlKey||e.metaKey||document.querySelector('dialog[open]')||e.target.matches('input,select,textarea'))return;
  if(e.key===' ' && !e.target.closest('button,a')){e.preventDefault();$('play').click()}
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();seek(frame+(e.key==='ArrowLeft'?-1:1))}
});
for(const b of all('[data-mode]'))b.onclick=()=>{mode=b.dataset.mode;draw()};
for(const b of all('[data-camera]'))b.onclick=()=>changeView(current,b.dataset.camera,()=>{
  camera=b.dataset.camera;
  draw();
  if(camera!=='samples')scene.reset(camera);
});
function fallback(){
  all('[data-camera]').filter(b=>b.dataset.camera!=='samples').forEach(b=>b.disabled=true);
  if(!waiting&&current)changeView(current,'samples',()=>{camera='samples';draw();notice(t('fallback'))});
  else camera='samples';
}
let loader;
function changeView(c,view,show){
  if(loader){
    setPlaying(false);
    loader(c,view,show);
  }else show();
}
if(['a','both','b'].includes(initial.get('mode')))mode=initial.get('mode');
if(['detail','wide','top','samples'].includes(initial.get('view')))camera=initial.get('view');
const requested=cases.find(c=>String(c.seed)===initial.get('seed'))||cases[0];
const c=(requested.seed===data.sweep?.seed&&recipes.get(initial.get('mm')+'-'+initial.get('steps')))||requested;
const stamp=/^\d+$/.test(initial.get('f'))?Number(initial.get('f')):null;
function initialPanel(){
  if(initial.get('panel')==='changes')$('compareCode').click();
  if(initial.get('panel')==='scores'&&data.benchmark){
    const seed=Number(initial.get('layout'));
    const match=Object.entries(suites).find(([,s])=>Number.isInteger(seed)&&seed>=s.first_seed&&seed<s.first_seed+100);
    if(match){
      suiteName=match[0];layoutIndex=seed-match[1].first_seed;
      if(Object.hasOwn(match[1].runs,initial.get('policy')))policyName=initial.get('policy');
    }
    $('results').click();
  }
  if(initial.get('panel')==='tune'&&data.sweep)$('tune').click();
  if(initial.get('panel')==='cloud'&&current.cloud)$('depth').click();
}
function start(){
  if(waiting){
    // Keep a comparison open and honor any seek made before Three.js arrived.
    waiting=false;
    draw();
  }else{
    selectCase(c,stamp);
    initialPanel();
  }
  if(!scene)notice(t('fallback'));
  if(camera!=='samples'){
    scene.reset(camera);
    if(initial.has('pose'))scene.restore(initial.get('pose'));
  }
}
async function boot(){
  if(waiting){
    selectCase(c,stamp);
    $('earlyChanges').onclick=()=>$('compareCode').click();
    $('earlyChanges').prepend($('compareCode').querySelector('svg').cloneNode(true));
    document.body.dataset.interactive='';
    initialPanel();
  }
  try{
    const {createScene}=await import('./scene.js');
    scene=createScene($('surface'),data.geometry);
  }catch{scene=null}
  // The single-file CLI export bundles the scene and never fetches resources.
  if(waiting)loader=createLoader(data.assets,scene,()=>lang,data.sweep);
  if(!scene)fallback();
  $('surface').addEventListener('webglcontextlost',e=>{
    e.preventDefault();
    // Keep the inert scene available to controls until camera data arrives.
    if(waiting)scene=null;
    fallback();
    if(waiting)changeView(current,'samples',start);
  });
  changeView(current??c,camera,start);
}
boot();
