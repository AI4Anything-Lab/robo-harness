const $ = id => document.getElementById(id);
let state = null, token = '', posting = false, settings = null, signature = '', frameTime = null, offline = false;
const opened = new Map();
let archive=null, historyItems=[];
const statusNames = {disconnected:'尚未连接',connecting:'正在准备机器人…',ready:'准备就绪',working:'正在处理任务…',finished:'本轮已结束',error:'任务遇到问题',stopping:'正在停止…',stopped:'已确认停止',stop_failed:'停止尚未确认'};
const effectNames = {robo_run_policy:'执行 Python 策略',robo_observe:'观察当前场景',robo_verify:'验证任务结果',robo_stop:'停止机器人',robo_execute:'执行动作',robo_sequence:'执行动作序列'};
const actionNames = {list:'查找机器人',describe:'读取机器人能力',connect:'连接机器人',acquire:'获取控制权',arm:'准备执行',disarm:'解除使能',release:'释放控制权'};
const effectStates = {pending:'准备中',running:'执行中',blocked:'等待确认',completed:'已完成',failed:'失败',cancelled:'已取消',skipped:'已跳过'};
function el(tag, cls='', text='') { const n=document.createElement(tag);n.className=cls;n.textContent=text;return n; }
function btn(text, cls, action) { const n=el('button',cls,text);n.type='button';n.onclick=action;return n; }
function notice(text) { $('notice').textContent=text;$('notice').hidden=!text; }
async function request(action,data={}) {
 const r=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Console-Token':token},body:JSON.stringify(data)});
 const d=await r.json(); if(!r.ok)throw Error(d.error||'操作失败');return d;
}
async function command(action,data={}) {
 if(posting)return;posting=true;notice('');renderControls();
 try{state=await request(action,data);render();return true;}catch(e){notice(e.message);return false;}finally{posting=false;renderControls();}
}
function codeCard(code,id,label='Python') {
 const card=el('details','policy-card');card.open=opened.get(id)??true;
 card.ontoggle=()=>opened.set(id,card.open);
 const head=el('summary','demo-code-head');head.append(el('span','badge',label));
 const copy=btn('复制','copy',async()=>{try{await navigator.clipboard.writeText(code);copy.textContent='已复制';}catch{notice('请选中代码复制');}});
 copy.onclick=async e=>{e.preventDefault();try{await navigator.clipboard.writeText(code);copy.textContent='已复制';}catch{notice('请选中代码复制');}};
 head.append(copy);card.append(head,el('pre','',code));return card;
}
function textMessage(text) {
 const body=el('div','message message-body');
 for(const [i,part] of text.split(/```(?:python)?\n?/).entries()) {
  if(i%2)body.append(codeCard(part,'text-'+text.slice(0,30)+i));else body.append(el('div','prose',part));
 }
 return body;
}
function verification(entries) {
 let result=null;
 const last=entries.findLastIndex(e=>e.type==='instruction');
 for(const e of entries.slice(Math.max(0,last))){const o=e.state?.output||{};const m=/Policy completed · (passed|failed|not_verified)/.exec(e.state?.display?.message||'');
 result=o.policy?.taskOutcome||o.policy?.task_outcome||o.report?.status||m?.[1]||result;}
 return result;
}
function render() {
 if(!state)return;
 const shown=archive||state;
 const entries=shown.entries||[],has=entries.length>0;
 $('welcome').hidden=has;$('conversation').hidden=!has;document.body.classList.toggle('has-chat',has);
 $('currentTask').hidden=!(state.entries||[]).length;$('currentTask').title=(state.entries||[]).find(e=>e.type==='instruction')?.text||'当前任务';$('currentTask').setAttribute('aria-label','当前任务');
 const title=entries.find(e=>e.type==='instruction')?.text||'新任务';$('taskTitle').textContent=title;$('taskLabel').textContent=(state.entries||[]).find(e=>e.type==='instruction')?.text||'当前任务';
 $('composerDock').hidden=!!archive;$('archiveFooter').hidden=!archive;$('archiveFooter').querySelector('span').textContent=archive?.has_older?'最近 200 条历史记录 · 场景不会恢复':'历史对话 · 机器人场景不会恢复';
 const hasCode=!archive&&(entries.some(e=>e.detail?.input?.code)||(shown.approvals||[]).some(e=>e.detail?.effect?.input?.code));
 $('workspace').hidden=!hasCode;document.body.classList.toggle('execution-layout',hasCode);
 const sig=JSON.stringify([entries,shown.approvals,shown.status,shown.stop]);
 if(sig!==signature){
  signature=sig;const root=$('conversation'),bottom=root.scrollHeight-root.scrollTop-root.clientHeight<90;const scroll=root.scrollTop;root.replaceChildren();
  let tools=[];const flush=()=>{if(!tools.length)return;const group=el('details','tool-group');const key=tools[0].id;group.open=opened.get(key)||false;group.ontoggle=()=>opened.set(key,group.open);
   const running=tools.find(e=>['running','blocked'].includes(e.state?.status));
   const title=e=>actionNames[e.detail?.input?.action]||effectNames[e.detail?.toolName||e.detail?.tool_name]||e.title;
   group.append(el('summary','',running?title(running):`${tools.length} 项机器人操作`));
   for(const e of tools){const row=el('div','tool-row');row.append(el('span','',title(e)),el('span','',effectStates[e.state?.status]||e.state?.status));group.append(row);}root.append(group);tools=[];};
  for(const e of entries){if(e.type==='effect'&&!e.detail?.input?.code){tools.push(e);continue;}flush();
   if(e.type==='instruction'){const n=el('div','message user');n.append(el('div','user-bubble',e.text));root.append(n);}
   else if(e.type==='message')root.append(textMessage(e.text));
   else if(e.detail?.input?.code){root.append(codeCard(e.detail.input.code,e.id,'Python · '+(effectStates[e.state?.status]||'')));if(e.state?.error?.message)root.append(el('div','policy-error',e.state.error.message));}
  }flush();
  for(const a of shown.approvals||[]){const input=a.detail?.effect?.input||{},card=el('section','approval');
   if(input.code&&!entries.some(e=>e.detail?.input?.code===input.code))card.append(codeCard(input.code,a.id));
   card.append(el('p','',input.code?'代码已生成，确认后执行':input.action==='arm'?'允许机器人执行当前任务？':a.title||'确认机器人操作'));
   if(!input.code&&input.action!=='arm')card.append(el('pre','approval-detail',JSON.stringify(input,null,2)));
   card.append(btn('确认执行','primary',()=>command('approve',{id:a.id,approve:true})),btn('拒绝','secondary',()=>command('approve',{id:a.id,approve:false})));root.append(card);
  }
  if(shown.status==='finished'&&entries.slice(Math.max(0,entries.findLastIndex(e=>e.type==='instruction'))).some(e=>e.detail?.input?.code)){const outcome=verification(entries);root.append(el('div','outcome '+(outcome==='passed'?'passed':''),outcome==='passed'?'任务验证通过':outcome==='failed'?'任务未通过验证':'本轮已结束 · 尚无通过验证的结果'));}
  if(shown.stop)root.append(el('div','outcome',shown.stop.all_acknowledged||shown.stop.allAcknowledged?'机器人已确认停止':'停止尚未确认，请重试停止'));
  root.scrollTop=bottom?root.scrollHeight:scroll;
 }
 if(hasCode&&shown.frame_time&&frameTime!==shown.frame_time){frameTime=shown.frame_time;$('robotFrame').src='/api/frame?t='+frameTime;$('cameraEmpty').hidden=true;}
 $('videoBadge').textContent=offline?'连接已断开':shown.status==='stopped'?'已停止':shown.status==='stopping'?'正在停止':shown.status==='stop_failed'?'停止未确认':entries.some(e=>e.detail?.input?.code&&e.state?.status==='running')?'执行中':'当前画面';
 if(shown.error)notice(shown.error);
 renderControls();
}
$('robotFrame').onerror=()=>{$('cameraEmpty').textContent='画面暂不可用';$('cameraEmpty').hidden=false;};$('robotFrame').onload=()=>{$('cameraEmpty').hidden=true;};
function renderControls(){
 const busy=!!state?.busy,blocked=['stopping','stop_failed'].includes(state?.status);
 $('send').hidden=busy||blocked;$('stopTask').hidden=!(busy||blocked);
 $('send').disabled=posting||offline||!$('prompt').value.trim();$('stopTask').disabled=state?.status==='stopping';
 $('reset').disabled=busy||posting;$('scene').value=state?.scene||'Lift';$('scene').disabled=busy||posting||!!state?.entries?.length;
 $('runStatus').hidden=!busy&&!blocked&&!posting;
 $('runStatus').textContent=state?.approvals?.length?'等待你确认执行':posting?'正在准备…':statusNames[state?.status]||'';
 $('connection').textContent=archive?'历史记录':offline?'连接中断':statusNames[state?.status]||'正在连接…';
 $('modelLabel').textContent=settings?.model||'配置 API';
}
async function poll(){try{const r=await fetch('/api/state',{cache:'no-store'});if(!r.ok)throw Error();state=await r.json();token=state.token;offline=false;render();}catch{offline=true;renderControls();}setTimeout(poll,state?.busy?300:1000);}
async function loadSettings(){const r=await fetch('/api/settings',{cache:'no-store'});if(!r.ok)throw Error('设置加载失败');settings=await r.json();renderControls();}
async function showSettings(){try{await loadSettings();$('baseUrl').value=settings.base_url;$('apiModel').value=settings.model;$('protocol').value=settings.protocol;$('supportsImages').checked=settings.supports_images;$('apiKey').value='';$('apiKey').placeholder=settings.has_key?'已保存，留空保持不变':'输入 API Key';$('settingsMessage').textContent='';$('settings').showModal();}catch(e){notice(e.message);}}
function formSettings(){return {base_url:$('baseUrl').value.trim(),model:$('apiModel').value.trim(),protocol:$('protocol').value,supports_images:$('supportsImages').checked,max_output_tokens:settings?.max_output_tokens||16384};}
async function configure(action,clear=false){
 const buttons=$('settings').querySelectorAll('button');buttons.forEach(b=>b.disabled=true);$('settingsMessage').textContent=action==='test-settings'?'正在测试连接…':'正在保存…';
 try{const d=await request(action,{settings:formSettings(),api_key:$('apiKey').value,clear_key:clear});if(action==='settings'){settings=d;$('apiKey').value='';$('apiKey').placeholder=d.has_key?'已保存，留空保持不变':'输入 API Key';} $('settingsMessage').textContent=action==='test-settings'?'连接成功（一次小额模型请求），可保存配置':'设置已保存';renderControls();}catch(e){$('settingsMessage').textContent=e.message;}finally{buttons.forEach(b=>b.disabled=false);}
}
$('taskform').onsubmit=async e=>{e.preventDefault();if(posting||state?.busy)return;const prompt=$('prompt').value.trim();if(!prompt)return;
 if(!settings?.configured){await showSettings();return;}
 if(!state?.connected){if(!await command('connect'))return;}
 if(await command('task',{instruction:prompt})){$('prompt').value='';renderControls();}
};
$('prompt').oninput=renderControls;
$('prompt').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('taskform').requestSubmit();}};
$('stopTask').onclick=async()=>{try{state=await request('stop');render();}catch(e){notice(e.message);}};
$('reset').onclick=async()=>{archive=null;if(await command('new',{scene:$('scene').value,seed:Math.floor(Math.random()*99999)})){signature='';frameTime=null;loadHistory();$('robotFrame').removeAttribute('src');$('cameraEmpty').hidden=false;$('prompt').value='';$('prompt').focus();render();}};
$('scene').onchange=()=>command('new',{scene:$('scene').value,seed:4701});
$('openSettings').onclick=showSettings;$('modelLabel').onclick=showSettings;
$('closeSettings').onclick=()=>{$('apiKey').value='';$('settings').close();};
$('saveSettings').onclick=()=>configure('settings');$('testSettings').onclick=()=>configure('test-settings');$('clearKey').onclick=()=>configure('settings',true);
$('settings').addEventListener('close',()=>{$('apiKey').value='';});
$('dismissNotice').onclick=()=>notice('');
window.roboAction=action=>{if(action==='settings')showSettings();if(action==='new')$('reset').click();if(action==='stop')$('stopTask').click();};
async function loadHistory(){try{const r=await fetch('/api/history');if(!r.ok)return;historyItems=(await r.json()).items||[];const list=$('history');list.replaceChildren();for(const item of historyItems){const b=btn('', 'history-item',()=>openArchive(item.id));b.title=item.title;b.append($('currentTask').querySelector('svg').cloneNode(true),el('span','nav-label',item.title));list.append(b);}}catch{ /* Retry on the next refresh. */ }}
async function openArchive(id){try{const r=await fetch('/api/history?id='+encodeURIComponent(id));if(!r.ok)throw Error('无法读取历史记录');const d=await r.json();archive={...d,status:'archive',busy:false,approvals:[],stop:null,frame_time:null};signature='';render();if(d.has_older)notice('当前显示最近 200 条记录');}catch(e){notice(e.message);}}
$('returnLive').onclick=()=>{archive=null;signature='';render();};$('currentTask').onclick=()=>{archive=null;signature='';render();};
loadHistory();setInterval(loadHistory,15000);
poll();loadSettings().catch(e=>notice(e.message));
