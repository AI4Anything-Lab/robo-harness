// The Astra boundary is deliberately limited to plans this simulator can verify.
function parseAstraPlan(text) {
  let value;
  try { value=JSON.parse(text); } catch { return {error:"invalid_json"}; }
  if(!value || Object.getPrototypeOf(value)!==Object.prototype) return {error:"invalid_plan"};
  if(Object.keys(value).sort().join(",")!=="action,reply,target,x,y")return {error:"invalid_fields"};
  if(!["hover","stack","place","answer","clarify"].includes(value.action) ||
      typeof value.reply!=="string" || !value.reply.trim() || value.reply.length>240)
    return {error:"invalid_plan"};
  if(value.action==="hover") {
    if(!["red","green"].includes(value.target)||value.x!==null||value.y!==null)return {error:"invalid_target"};
  } else if(value.action==="place") {
    if(value.target!==null||!Number.isFinite(value.x)||!Number.isFinite(value.y)||
       value.x<=0||value.x>=1||value.y<=0||value.y>=1)return {error:"invalid_destination"};
  } else if(value.action==="stack") {
    if(value.target!==null||value.x!==null||value.y!==null)return {error:"invalid_stack"};
  } else if(value.target!==null||value.x!==null||value.y!==null)return {error:"invalid_answer"};
  return {plan:value};
}

function pointInPolygon(point,polygon) {
  if(!Array.isArray(point)||point.length!==2||!Array.isArray(polygon)||polygon.length<3)return false;
  let inside=false;
  for(let i=0,j=polygon.length-1;i<polygon.length;j=i++) {
    const a=polygon[i],b=polygon[j];
    if(!Array.isArray(a)||!Array.isArray(b)||a.length!==2||b.length!==2)return false;
    const crosses=(a[1]>point[1])!==(b[1]>point[1])&&
      point[0]<(b[0]-a[0])*(point[1]-a[1])/(b[1]-a[1])+a[0];
    if(crosses)inside=!inside;
  }
  return inside;
}

function validateAstraScene(plan,frame) {
  if(!frame?.targets||!frame?.overlay)return "The current camera measurements are incomplete.";
  if(plan.action==="hover"&&!frame.targets[plan.target])return "That block is not clearly visible in the current camera view.";
  if(plan.action==="stack"&&(!frame.targets.red||!frame.targets.green))return "Both blocks must be clearly visible before planning a stack.";
  if(plan.action==="place") {
    const point=[plan.x,plan.y],overlay=frame.overlay;
    if(!pointInPolygon(point,overlay.table))return "The proposed placement point is outside the visible table area.";
    const distance=(other)=>Array.isArray(other)&&other.length===2?Math.hypot(point[0]-other[0],point[1]-other[1]):Infinity;
    if(distance(overlay.red)<0.06||distance(overlay.green)<0.06)return "The proposed placement point is too close to a block.";
    if(distance(overlay.hand)<0.08)return "The proposed placement point is too close to the robot arm.";
  }
  return null;
}

let astraReady=false,astraRequest=null,astraAfterStop=null,astraSequence=0;
let astraConversation=[];
function resetAstraConversation(){astraConversation=[];}
function confirmAstraStop(){if(astraAfterStop)astraAfterStop.acknowledged=true;}
function takeAstraAfterStop(frame,task) {
  if(!astraAfterStop?.acknowledged)return null;
  if(astraAfterStop.task!==task){astraAfterStop=null;return null;}
  if(!frame||["running","stopping","unconfirmed","failed"].includes(frame.status))return null;
  const request=astraAfterStop;
  astraAfterStop=null;
  return request;
}
const astraEchoes=new Map();
function consumeAstraEcho(text) {
  const count=astraEchoes.get(text)||0;
  if(!count)return false;
  if(count===1)astraEchoes.delete(text);else astraEchoes.set(text,count-1);
  return true;
}
function nativeAstra() {
  return typeof window!=="undefined" && window.webkit?.messageHandlers?.astra;
}
function setAstraState(state={}) {
  astraReady=!!state.configured;
  if(state.baseURL)$("astraEndpoint").value=state.baseURL;
  $("astraStatus").textContent=astraReady
    ? tr("Key saved in Keychain","Key 已保存到钥匙串")
    : tr("Add your API key to enable","添加 API Key 后启用");
}
function cancelAstra(quiet=true) {
  if(!astraRequest&&!astraAfterStop)return;
  if(astraRequest)nativeAstra()?.postMessage({action:"cancel",id:astraRequest.id});
  if(astraRequest&&astraConversation.at(-1)?.role==="user"&&astraConversation.at(-1)?.text===astraRequest.text)astraConversation.pop();
  const card=astraRequest?.card;
  if(card){card.textContent=tr("Cancelled","已取消");card.className="message event";}
  astraRequest=null;
  astraAfterStop=null;
  if(quiet)say(tr("Astra request cancelled","已取消模型请求"));
}
function askAstra(text,source) {
  const bridge=nativeAstra();
  if(!bridge){say(tr("Astra is available in the installed Mac app.","Astra 需要在已安装的 Mac App 中使用。"));return;}
  if(!astraReady){say(tr("Add an API URL and key in Preferences first.","请先在偏好设置中填写 API 地址和 Key。"));preferences();$("astraConfig").open=true;return;}
  cancelAstra(false);
  const query={text:text.slice(0,400),source,task:library?.current??"",id:"astra-"+Date.now()+"-"+(++astraSequence)};
  if(["running","stopping"].includes(latest?.status)) {
    astraAfterStop=query;
    say(tr("Stopping before I inspect a fresh frame…","正在停稳机械臂，再分析最新画面…"));
    send("stop",{source:"model",text:tr("Astra plan request","请求 Astra 规划")});
    return;
  }
  requestAstra(query);
}
function requestAstra(query) {
  const bridge=nativeAstra();
  if(!bridge||!latest)return;
  if(["running","stopping","unconfirmed","failed"].includes(latest.status)){
    say(tr("Wait for a safe, confirmed state before asking Astra.","请等待安全、已确认的状态后再请求 Astra。"));
    return;
  }
  astraEchoes.set(query.text,(astraEchoes.get(query.text)||0)+1);
  message(query.text,"user");
  const card=message(tr("Looking at the current scene…","正在观察当前场景…"),"event");
  astraConversation.push({role:"user",text:query.text});
  astraConversation=astraConversation.slice(-8);
  const history=astraConversation.slice(0,-1);
  astraRequest={...query,card,frame:latest.frame,revision:latest.revision,seed:latest.seed,goal:latest.goal,status:latest.status};
  send("note",{source:query.source,text:query.text});
  say(tr("GPT-6.3 Astra · examining frame F","GPT-6.3 Astra · 正在分析画面 F")+latest.frame);
  bridge.postMessage({
    action:"ask",id:query.id,prompt:query.text,image:latest.image,
    frame:latest.frame,seed:latest.seed,state:latest.status,history
  });
}
function saveAstraConfig() {
  const bridge=nativeAstra(),url=$("astraEndpoint").value.trim(),key=$("astraKey").value;
  if(!bridge){say(tr("Use Astra in the installed Mac app.","请在已安装的 Mac App 中配置 Astra。"));return;}
  const id="save-"+Date.now()+"-"+(++astraSequence);
  bridge.postMessage({action:"save",id,baseURL:url,apiKey:key});
  $("astraKey").value="";
  $("astraStatus").textContent=tr("Saving to Keychain…","正在保存到钥匙串…");
}
window.roboAstraState=setAstraState;
window.roboAstraResult=function(result) {
  if(result?.id?.startsWith("save-")||result?.id?.startsWith("clear-")) {
    if(result.ok)setAstraState(result);
    else $("astraStatus").textContent=result.error||tr("Could not save settings.","设置保存失败。");
    return;
  }
  const active=astraRequest;
  if(!active||result?.id!==active.id)return;
  astraRequest=null;
  const currentTask=library?.current??"";
  if(active.task!==currentTask||["running","stopping","unconfirmed","failed"].includes(latest?.status)) {
    if(astraConversation.at(-1)?.role==="user")astraConversation.pop();
    active.card.textContent=tr("Scene changed · ask again from the current frame.","场景已变化，请基于当前画面重新提问。");
    active.card.className="message event";
    return;
  }
  if(!latest||active.seed!==latest.seed||active.revision!==latest.revision||active.goal!==latest.goal) {
    if(astraConversation.at(-1)?.role==="user")astraConversation.pop();
    active.card.textContent=tr("The simulator changed while Astra was thinking. No plan was applied.","Astra 思考期间仿真状态已变化，未应用计划。");
    active.card.className="message event";
    return;
  }
  if(!result.ok) {
    if(astraConversation.at(-1)?.role==="user")astraConversation.pop();
    active.card.textContent=result.error||tr("Astra request failed safely; no action was sent.","Astra 请求失败，未执行动作。");
    active.card.className="message bad";
    say(active.card.textContent);
    return;
  }
  const parsed=parseAstraPlan(result.text);
  if(parsed.error) {
    if(astraConversation.at(-1)?.role==="user")astraConversation.pop();
    active.card.textContent=tr("Astra returned an invalid plan. No action was sent.","Astra 返回了无效计划，未执行动作。");
    active.card.className="message bad";
    say(active.card.textContent);
    return;
  }
  const p=parsed.plan;
  const sceneError=validateAstraScene(p,latest);
  if(sceneError) {
    if(astraConversation.at(-1)?.role==="user")astraConversation.pop();
    active.card.textContent=tr(sceneError,"当前画面不支持这项计划。请重新观察场景后再试。");
    active.card.className="message bad";
    return;
  }
  if(p.action==="answer"||p.action==="clarify") {
    active.card.textContent=p.reply;
    active.card.className="message assistant";
    astraConversation.push({role:"assistant",text:p.reply});
    astraConversation=astraConversation.slice(-8);
    send("note",{source:"model",text:"GPT-6.3 Astra · "+p.reply});
    voice?.speak(p.reply);
    return;
  }
  active.card.textContent=p.reply+" · "+tr("Preview only","仅预览");
  active.card.className="message assistant";
  astraConversation.push({role:"assistant",text:p.reply});
  astraConversation=astraConversation.slice(-8);
  send("note",{source:"model",text:"GPT-6.3 Astra · "+p.reply});
  if(p.action==="stack")send("preview",{goal:"stack",source:"model",text:"Astra · Stack 1 → 2"});
  else if(p.action==="hover")send("preview",{goal:"hover",target:p.target,source:"model",text:"Astra · "+targetName(p.target)});
  else if(p.action==="place")send("select",{frame:latest.frame,x:p.x,y:p.y,source:"model",text:"Astra · "+tr("Place 1 on the table","将 1 号放到台面")});
}
