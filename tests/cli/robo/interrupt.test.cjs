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
    $:id => fields[id] ??= {value:""}, label:x=>x, tr:en=>en, setDraft(){},say(){},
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
  for(const text of ["这个动作取消掉吧。","Please cancel the current move now.","麻烦把当前任务撤销了，谢谢。","现在就把这个动作取消掉。","Cancel this command right now, please.","Cancel that move, please.","Cancel that move, please! Thanks.","Kindly cancel this action.","请取消当前任务，谢谢。","取消任务，麻烦了。","Cancel that move.","Please cancel this action","Abort the current movement","取消这次动作","取消任务"]) {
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
