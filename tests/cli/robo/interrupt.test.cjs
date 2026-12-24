const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function session(status = "running") {
  const source = name => fs.readFileSync("vibe/cli/robo/" + name + ".js", "utf8");
  const live = source("live"), workspace = source("workspace");
  const packets = [], requests = [], cards = [], fields = {model:{value:"astra"}};
  const page = {
    window:{webkit:{messageHandlers:{astra:{postMessage:q => requests.push(q)}}}},
    library:{current:"desk"}, revision:3, recording:false, pending:false, voice:null,
    latest:{frame:6, seed:1203, goal:"pick", requested_goal:"pick", requested_object:"red",
      status, phase:"open", revision:3, plan_id:2, phase_id:1, proposal_id:0,
      image:"before", targets:{red:[1,0,0],green:[0,0,0]}, overlay:{}},
    $:id => fields[id] ??= {value:""}, label:x=>x, tr:en=>en, setDraft(){},say(){},showWorkspace(){},
    WebSocket:{OPEN:1}, ws:{readyState:1,send:data=>packets.push(JSON.parse(data))},
    message:text=>{const card={textContent:text};cards.push(card);return card;},
  };
  vm.createContext(page);
  vm.runInContext([source("voice"),source("sorting"),source("astra"),
    workspace.slice(workspace.indexOf("function statusAnswer("),workspace.indexOf("function studio(")),
    live.slice(live.indexOf("function send("),live.indexOf("function transform("))].join("\n"),page);
  page.window.roboAstraState({configured:true});
  const submit=(text,source="text")=>page.dispatch(page.intent(text,true),text,source);
  const reply=(id,action="pick")=>page.window.roboAstraResult({id,ok:true,text:JSON.stringify(
    action==="pick"?{action,object:"red",support:null,x:null,y:null,reply:"Old red"}:
    {action,target:null,x:null,y:null,reply:"Block 1, red."})});
  return {page,packets,requests,cards,submit,reply};
}
test("a changed target revokes motion and waits for the new measured frame",()=>{
  for(const text of ["我改主意了，改抓绿色的那块。","麻烦你，把目标换成2号。","我想换个目标，拿绿块。","改一下，拿绿块。","改一下目标，拿起2号。","换个目标，抓绿块。","更正一下，拿起绿块。","改拿绿块","请改抓2号","现在换成绿块","换拿另一个","Pick up green instead","Switch to block 2"]) {
    const {page,packets,requests,submit,reply}=session();
    page.askAstra("old question","text");
    const old=requests[0].id;
    submit(text);
    assert.ok(packets.some(x=>x.action==="stop"&&x.correction),text);
    assert.equal(requests.at(-1).action,"cancel");
    assert.equal(page.takeAstraAfterStop(page.latest,"desk"),null);
    page.confirmAstraStop({frame:7,revision:4,text:"Operator stop"});
    Object.assign(page.latest,{status:"stopped",revision:4,frame:7,plan_id:3,
      requested_goal:null,requested_object:null,goal:"none",image:"after"});
    assert.equal(page.takeAstraAfterStop(page.latest,"desk"),null);
    page.latest.frame=8;
    page.requestAstra(page.takeAstraAfterStop(page.latest,"desk"));
    assert.equal(requests.at(-1).prompt,text);
    assert.equal(requests.at(-1).image,"after");
    reply(old);
    assert.ok(!packets.some(x=>x.action==="preview"||x.action==="resume"));
  }
});
test("cancellation drops old plans, requests and retries, while pauses are resumable",()=>{
  for(const text of ["Scratch that. Drop the current task.","Forget my last instruction.","Please ditch this operation.","Drop the plan.","Call off the current action.","Go ahead and cancel this pickup, please.","Would you please call this operation off?","I want you to abort the ongoing grab.","Please go ahead and revoke that command.","请把正在做的这一步取消。","Cancel what you are doing right now, please.","请撤销你手上正在执行的那一步","Abort whatever you are working on immediately.","这个动作取消掉吧。","Please cancel the current move now.","麻烦把当前任务撤销了，谢谢。","现在就把这个动作取消掉。","Cancel this command right now, please.","Cancel that move, please.","Cancel that move, please! Thanks.","Kindly cancel this action.","请取消当前任务，谢谢。","取消任务，麻烦了。","Cancel that move.","Please cancel this action","Abort the current movement","取消这次动作","取消任务"]) {
    const {page,packets,requests,submit,reply}=session();
    page.askAstra("old","text");
    submit(text,"voice");
    assert.ok(packets.some(x=>x.action==="stop"&&x.correction),text);
    Object.assign(page.latest,{status:"stopped",goal:"none",requested_goal:null,can_resume:false});
    reply(requests[0].id);
    page.retryAstra();
    submit("run");
    assert.equal(requests.filter(q=>q.action==="ask").length,1);
    assert.ok(!packets.some(x=>["resume","preview"].includes(x.action)));
  }
  for(const text of ["pause","停","pause please"]) {
    const {packets,submit}=session();
    submit(text);
    assert.ok(packets.some(x=>x.action==="stop"&&!x.correction),text);
  }
});
test("progress never stops the current motion and observations cannot create plans",()=>{
  for(const text of ["现在进度怎么样？","这个动作取消了吗？","我想知道，已经改抓绿块了吗？","进度","现在到哪了？","what is the status?","改拿绿块了吗？","改一下目标了吗？","为什么改一下目标就停了？","Did you change the target?","How do I cancel that move, please?"]) {
    const {packets,submit}=session();
    submit(text);
    assert.ok(!packets.some(x=>x.action==="stop"),text);
  }
  for(const text of ["只观察，不移动。哪块积木的中心距离夹爪更远？回答编号和颜色。",
    "不要移动，哪个方块离夹爪近？","Without moving, which block is farther from the gripper?"]) {
    const {submit,requests,reply,cards,packets}=session("ready");
    submit(text);
    assert.equal(requests.at(-1)?.prompt,text);
    reply(requests.at(-1).id);
    assert.ok(packets.every(x=>x.action==="note"));
    submit(text);
    reply(requests.at(-1).id,"answer");
    assert.equal(cards.at(-1).textContent,"Block 1, red.");
  }
});

test("a stop may cross a phase but never a task or plan boundary",()=>{
  for(const boundary of ["phase","task","plan","revision","observation"]) {
    const {page,packets,requests}=session();
    page.askAstra("interrupt", "text",false,boundary==="observation");
    page.latest.phase_id++;
    page.latest.frame++;
    if(boundary==="task") page.library.current="other";
    if(boundary==="plan") page.latest.plan_id++;
    if(boundary==="revision") page.latest.revision++;
    page.window.roboAstraResult({id:requests[0].id,ok:true,text:JSON.stringify({
      action:"stop",target:null,x:null,y:null,reply:"Stop"})});
    assert.equal(packets.filter(p=>p.action==="stop").length,boundary==="phase"?1:0,boundary);
  }
});

test("a withdrawn request cannot stop a replacement execution",()=>{
  const {page,submit,requests,packets,reply}=session();
  page.askAstra("earlier request","text");
  const id=requests[0].id;
  submit("Go ahead and call it off.");
  assert.ok(packets.some(p=>p.action==="stop"&&p.correction));
  Object.assign(page.latest,{plan_id:8,revision:6,requested_object:"green"});
  packets.length=0;
  reply(id,"stop");
  assert.equal(packets.length,0);
  for(const text of ["Do not call off the action.","How do I cancel this pickup?","Did you call it off?","If the light changes, cancel it."])
    assert.notEqual(page.intent(text,true)?.action,"cancel_preview",text);
});

test("unknown imperatives cannot race a running grasp while the model decides",()=>{
  for(const text of ["Let's shelve this for today.","Strike my previous request."]) {
    const {page,submit,requests,packets,reply}=session();
    page.askAstra("earlier request","text");
    const id=requests[0].id;
    submit(text);
    assert.ok(packets.some(p=>p.action==="stop"&&p.correction),text);
    assert.equal(requests.filter(q=>q.action==="ask").length,1);
    Object.assign(page.latest,{plan_id:9,revision:5,requested_object:"green"});
    packets.length=0;
    reply(id,"stop");
    assert.equal(packets.length,0);
  }
  for(const text of ["Drop the red block","Did you forget my request?","Don't drop the task"])
    assert.notEqual(session().page.intent(text,true)?.action,"cancel_preview",text);
});

test("retaining a plan neither grants nor withdraws authority",()=>{
  for(const status of ["preview","running"]) for(const mode of ["","astra"]) {
    for(const text of ["刚才那个抓取方案保留，别撤掉。","Keep the pickup as planned. Please don’t scrap it.","请保留刚才的夹取计划，别撤掉。","Keep our grasp as planned. Don’t discard it.","原来的计划留着就好，千万别把它取消了。","Leave the current plan intact. I do not want it cancelled.","原计划请保留，别撤销它。","I don’t want my plan canceled.","请别取消我刚才确认的计划。","Please keep my existing plan. Do not cancel it.","请保留我们之前批准的方案。","Do not cancel it. Keep our original plan.","不要取消我的计划。","不要取消计划，继续按原计划做。","请不要把我们刚才的任务撤销，照原计划执行。","Do not cancel my plan, keep going.","不要取消计划","请别撤销当前计划","Do not cancel the plan","Never cancel the plan","Don't cancel it.","Please don’t cancel the current task."]) {
      const {page,packets,requests,submit}=session(status);
      page.$("model").value=mode;
      submit(text);
      assert.deepEqual(packets.map(p=>p.action),["note","note"],text);
      assert.equal(requests.length,0);
      assert.equal(page.$("go").disabled,undefined);
    }
  }
});
test("retention composes with plan references and cannot authorize a new motion",()=>{
  const keep = [
    "还是按刚才的方案来，别把抓取任务撤了。",
    "Leave my pickup instructions alone. No need to cancel anything.",
    "别把抓取任务撤了，照原方案来。",
    "No need to discard the current pickup instructions.",
    "Keep our placement instructions intact; no need to revoke them.",
    "请不要撤销放置方案，还是按照之前的计划执行。",
  ];
  for(const status of ["preview","running"]) for(const mode of ["","astra"]) {
    for(const text of keep) {
      const {page,packets,requests,submit}=session(status);
      page.$("model").value=mode;
      submit(text);
      assert.equal(page.intent(text,true)?.action,"keep_plan",text);
      assert.deepEqual(packets.map(p=>p.action),["note","note"],text);
      assert.equal(requests.length,0);
    }
  }
  for(const text of ["No need to pick up red", "No need to cancel anything, stop!",
    "Keep my pickup instructions intact. Cancel the task.",
    "还是按刚才的方案来，别抓红块", "不要取消计划，急停"]) {
    const {page,packets,submit}=session();
    submit(text);
    assert.ok(packets.some(p=>p.action==="stop"),text);
  }
});

test("Never mind withdraws in both modes and forbidden motion stays forbidden",()=>{
  for(const status of ["preview","running"]) for(const mode of ["","astra"]) {
    for(const text of ["Never mind","Nevermind.","取消计划","Cancel the plan","不要拿起红块","Don't pick up red"]) {
      const {page,packets,requests,submit}=session(status);
      page.$("model").value=mode;
      submit(text,"voice");
      const controls=packets.filter(p=>p.action!=="note");
      assert.deepEqual(controls.map(p=>p.action),[status==="preview"?"cancel_preview":"stop"],text);
      if(status==="running") assert.equal(controls[0].correction,true);
      assert.equal(page.$("go").disabled,true);
      assert.equal(requests.length,0);
      Object.assign(page.latest,{status:"stopped",requested_goal:null,goal:"none",can_resume:false});
      submit("run");
      assert.ok(!packets.some(p=>["resume","preview"].includes(p.action)));
    }
  }
});

test("a preservation clause cannot override stop, cancellation or prohibited motion",()=>{
  for(const mode of ["","astra"]) {
    for(const text of ["不要取消计划，急停！","不要取消计划，取消任务","不要取消我的计划，但不要拿起红块","Do not cancel the plan, stop!","Don't cancel my plan, don't pick up red"]) {
      const {page,packets,submit}=session();
      page.$("model").value=mode;
      submit(text);
      assert.ok(packets.some(p=>p.action==="stop"),text);
      assert.ok(!packets.some(p=>p.action==="resume"||p.action==="preview"));
    }
  }
});

test("a clarification leaves the preview visible but cannot confirm it",()=>{
  for(const mode of ["","astra"]) {
    const {page,packets,requests,submit}=session("preview");
    page.$("model").value=mode;
    submit("红块还是绿块？");
    assert.equal(page.$("go").disabled,true);
    assert.equal(page.canConfirm(page.latest),false);
    submit("执行");
    assert.ok(packets.every(p=>p.action==="note"));
    assert.equal(requests.length,0);
    page.latest.plan_id++;
    assert.equal(page.canConfirm(page.latest),true);
  }
});

test("clarification alone has no withdrawal authority",()=>{
  for(const status of ["preview","running"]) for(const mode of ["","astra"]) {
    const {page,packets,requests}=session(status);
    page.$("model").value=mode;
    page.dispatch({action:"clarify"},"Which plan?","text");
    assert.ok(packets.every(p=>p.action==="note"));
    assert.equal(requests.length,0);
  }
});

test("an unresolved directive pauses without revoking or granting motion",()=>{
  const {page,packets,requests,submit,reply}=session();
  submit("Let's reconsider our options.");
  assert.ok(packets.some(p=>p.action==="stop"&&!p.correction));
  assert.equal(requests.length,0);
  page.confirmAstraStop({frame:7,revision:4,text:"Operator stop"});
  Object.assign(page.latest,{status:"stopped",revision:4,frame:8,image:"after"});
  page.requestAstra(page.takeAstraAfterStop(page.latest,"desk"));
  assert.equal(requests.at(-1).taskState.requested_object,"red");
  reply(requests.at(-1).id);
  assert.ok(packets.every(p=>["stop","note"].includes(p.action)));
});


test("ordinary pause requests stop locally without withdrawing the plan", () => {
  for (const model of ["", "astra"]) {
    for (const text of ["暂停一下", "先暂停一下", "请暂停一会儿", "暂停，谢谢", "暂停，保留计划", "Pause for a moment", "please pause briefly", "stop, thanks"]) {
      const {page, packets, requests, submit} = session();
      page.$("model").value = model;
      submit(text);
      assert.equal(packets.filter(p => p.action === "stop").length, 1, text);
      assert.ok(packets.every(p => p.action !== "cancel_preview" && !p.correction), text);
      assert.ok(!requests.some(r => r.action === "ask"), text);
    }
  }
  for (const text of ["不要暂停", "暂停了吗？", "If needed, pause for a moment", "Please don't pause", "你能暂停一下吗？"]) {
    const {page, packets, submit} = session();
    page.$("model").value = "";
    submit(text);
    assert.ok(!packets.some(p => p.action === "stop"), text);
  }
});

test("a sorting contact stop gives an available reset path instead of a dead end", () => {
  for (const model of ["", "astra"]) {
    for (const text of ["继续", "预览下一件抓取", "下一件麦片"]) {
      const {page, packets, requests, submit} = session("stopped");
      page.$("model").value = model;
      Object.assign(page.latest, {goal:"sort", locked:true, manual:true, done:["can"],
        order:["can", "cereal", "milk", "bread"], interrupted_phase:null});
      submit(text);
      assert.ok(packets.every(p => p.action === "note"), text);
      assert.match(packets.at(-1).text, /Reset scene/);
      assert.equal(requests.filter(r => r.action === "ask").length, 0);
    }
  }
});

test("novice capability questions and unknown requests give actionable local guidance", () => {
  for (const text of ["你能做什么？", "帮助！", "What can you do?"]) {
    const {page, packets, submit} = session("ready");
    page.$("model").value = "";
    submit(text);
    assert.ok(packets.every(p => p.action === "note"));
    assert.match(packets.at(-1).text, /pick up blocks/);
    assert.match(packets.at(-1).text, /Settings/);
  }
  for (const state of ["ready", "running"]) {
    const {page, packets, submit} = session(state);
    page.$("model").value = "";
    submit("我想把红色方块拿起来");
    assert.ok(packets.every(p => p.action === "note"));
    assert.match(packets.at(-1).text, /preview picking up red/);
    assert.match(packets.at(-1).text, state === "running" ? /still running/ : /No new action/);
  }
});


test("a sorting pause before contact can resume only with operator confirmation", () => {
  const {page, packets, submit} = session("stopped");
  page.$("model").value = "";
  Object.assign(page.latest, {goal:"sort", locked:false, manual:true, done:["can"],
    order:["can", "cereal", "milk", "bread"], interrupted_phase:null});
  assert.equal(page.canConfirm(page.latest), true);
  submit("继续");
  assert.ok(packets.every(p => p.action === "note"));
  assert.match(packets.at(-1).text, /Click Resume/);
  page.latest.locked = true;
  assert.equal(page.canConfirm(page.latest), false);
  page.latest.locked = false;
  page.latest.review_id = "pending";
  assert.equal(page.canConfirm(page.latest), false);
});


test("local target switches stop first and require a new post-stop preview", () => {
  const {page, packets, submit} = session();
  page.$("model").value = "";
  submit("换成绿块");
  assert.ok(packets.some(p=>p.action==="stop" && p.correction));
  assert.ok(!packets.some(p=>p.action==="preview"));
  packets.length = 0;
  Object.assign(page.latest, {status:"stopped", goal:"none", requested_goal:null,
    requested_object:null, interrupted_phase:null, frame:7, revision:4, plan_id:3});
  submit("换成绿块");
  assert.ok(packets.some(p=>p.action==="preview" && p.target==="green" && p.goal==="hover"));
  assert.ok(!packets.some(p=>p.action==="resume"));
});
