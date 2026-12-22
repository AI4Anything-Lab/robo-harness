const { test } = require("node:test"),
  assert = require("node:assert/strict"),
  fs = require("node:fs"),
  vm = require("node:vm");
const source = fs.readFileSync("vibe/cli/robo/astra.js", "utf8");
const context = { window: {} };
vm.createContext(context);
vm.runInContext(
  source +
    ";globalThis.parse=parseAstraPlan;globalThis.validate=validateAstraScene;globalThis.inPolygon=pointInPolygon;globalThis.confirmStop=confirmAstraStop;globalThis.takeAfterStop=takeAstraAfterStop;globalThis.deferAstra=q=>{astraAfterStop=q}",
  context,
);
const valid = (action, target = null, x = null, y = null, reply = "Inspect scene.") =>
  JSON.stringify({ action, target, x, y, reply });
test("accepts each fixed Robo action", () => {
  for (const text of [
    valid("hover", "green"),
    valid("stack"),
    valid("place", null, 0.2, 0.8),
    valid("answer", null, null, null, "The arm is ready."),
    valid("clarify"),
  ])
    assert.equal(context.parse(text).plan.action, JSON.parse(text).action);
});

test("accepts object-level grasp and arbitrary object-to-object placement goals", () => {
  const pick = {
    action: "pick",
    object: "red",
    support: null,
    x: null,
    y: null,
    reply: "Pick up block 1 and hold it.",
  };
  const transfer = {
    action: "place_on",
    object: "green",
    support: "red",
    x: null,
    y: null,
    reply: "Move block 2 onto block 1.",
  };
  assert.equal(context.parse(JSON.stringify(pick)).plan.action, "pick");
  assert.equal(context.parse(JSON.stringify(pick)).plan.object, "red");
  assert.equal(context.parse(JSON.stringify(transfer)).plan.action, "place_on");
  assert.equal(context.parse(JSON.stringify(transfer)).plan.object, "green");
  assert.equal(context.parse(JSON.stringify(transfer)).plan.support, "red");
  assert.ok(context.parse(JSON.stringify({ ...transfer, object: "red" })).error);
  assert.ok(context.parse(JSON.stringify({ ...pick, support: "green" })).error);
});
test("checks model actions against measured targets and the table", () => {
  const frame = {
    targets: { red: [0.2, 0.1, 0.8], green: [-0.2, 0.1, 0.8] },
    overlay: {
      red: [0.25, 0.45],
      green: [0.7, 0.45],
      hand: [0.5, 0.2],
      table: [
        [0.1, 0.2],
        [0.1, 0.9],
        [0.9, 0.9],
        [0.9, 0.2],
      ],
    },
  };
  assert.equal(context.validate(JSON.parse(valid("stack")), frame), null);
  assert.equal(
    context.validate(
      { action: "pick", object: "red", support: null, x: null, y: null },
      frame,
    ),
    null,
  );
  assert.equal(
    context.validate(
      { action: "place_on", object: "green", support: "red", x: null, y: null },
      frame,
    ),
    null,
  );
  assert.match(
    context.validate(
      { action: "place_on", object: "green", support: "red", x: null, y: null },
      { ...frame, targets: { red: frame.targets.red }, held: "" },
    ),
    /requested block is not clearly visible/,
  );
  assert.match(
    context.validate(
      { action: "pick", object: "red", support: null, x: null, y: null },
      { ...frame, held: "green" },
    ),
    /already holds/,
  );
  assert.match(context.validate(JSON.parse(valid("hover", "blue")), frame), /clearly visible/);
  assert.match(context.validate(JSON.parse(valid("place", null, 0.05, 0.5)), frame), /outside/);
  assert.match(
    context.validate(JSON.parse(valid("place", null, 0.27, 0.45)), frame),
    /close to a block/,
  );
  assert.match(
    context.validate(JSON.parse(valid("place", null, 0.5, 0.22)), frame),
    /close to the robot arm/,
  );
  assert.equal(context.validate(JSON.parse(valid("place", null, 0.5, 0.7)), frame), null);
});
test("waits for the acknowledged stop and its fresh idle frame", () => {
  const query = { id: "astra-stop", task: "task-a", text: "inspect" };
  context.deferAstra(query);
  assert.equal(context.takeAfterStop({ status: "stopped" }, "task-a"), null);
  context.confirmStop();
  assert.equal(context.takeAfterStop({ status: "running" }, "task-a"), null);
  assert.equal(context.takeAfterStop({ status: "stopped", frame: 12 }, "task-b"), null);
  context.deferAstra(query);
  context.confirmStop();
  assert.equal(context.takeAfterStop({ status: "stopped", frame: 12 }, "task-a").id, "astra-stop");
});
test("rejects malformed, hidden commands, and unsafe values", () => {
  for (const text of [
    "not json",
    JSON.stringify({ action: "run", target: null, x: null, y: null, reply: "Go" }),
    valid("hover", "blue"),
    valid("hover", "green", 0.5, 0.5),
    valid("stack", "green"),
    valid("place", null, 1, 0.5),
    valid("place", null, NaN, 0.5),
    valid("answer", null, null, null, "a".repeat(241)),
    JSON.stringify({
      action: "answer",
      target: null,
      x: null,
      y: null,
      reply: "ready",
      shell: "rm",
    }),
  ])
    assert.ok(context.parse(text).error, text);
});

test("a model order is a permutation with the active prefix locked", () => {
  const f = {
    goal: "sort",
    item: "milk",
    status: "running",
    order: ["can", "milk", "bread", "cereal"],
    done: ["can"],
  };
  const candidate = (order) =>
    context.parse(JSON.stringify({ action: "sort", order, reply: "Proposed." }));
  assert.ok(candidate(["can", "milk", "milk", "bread"]).error);
  assert.ok(context.validate(candidate(["can", "bread", "milk", "cereal"]).plan, f));
  assert.equal(context.validate(candidate(["can", "milk", "cereal", "bread"]).plan, f), null);
  assert.ok(context.validate(candidate(f.order).plan, { ...f, proposal: f.order }));
});
test("only same-item observations survive advancing motion", () => {
  const request = {
    task: "test",
    goal: "sort",
    plan_id: 4,
    phase_id: 1,
    proposal_id: 2,
    revision: 5,
    frame: 10,
    status: "running",
  };
  const now = { ...request, frame: 40 };
  assert.equal(context.compatibleFrame(request, now, "test"), true);
  for (const change of [
    { frame: 2 },
    { phase_id: 2 },
    { proposal_id: 3 },
    { revision: 6 },
    { status: "stopped" },
    { plan_id: 5 },
  ])
    assert.equal(context.compatibleFrame(request, { ...now, ...change }, "test"), false);
  assert.equal(context.compatibleFrame(request, now, "other"), false);
});
test("API failures distinguish token, quota, service and transport", () => {
  const local = { window: {}, tr: (en) => en };
  vm.createContext(local);
  vm.runInContext(source, local);
  const messages = ["auth", "limit", "upstream", "timeout", "network", "invalid"].map((code) =>
    local.failure({ code }),
  );
  assert.equal(new Set(messages).size, messages.length);
});

function modelSession() {
  const sent = [],
    native = [],
    fields = {};
  const page = {
    window: { webkit: { messageHandlers: { astra: { postMessage: (v) => native.push(v) } } } },
    library: { current: "desk" },
    recording: false,
    latest: {
      goal: "sort",
      status: "running",
      order: ["can", "milk", "bread", "cereal"],
      done: [],
      frame: 10,
      seed: 2702,
      revision: 1,
      plan_id: 1,
      phase_id: 1,
      proposal_id: 0,
      item: "can",
      image: "",
    },
    message: () => ({}),
    say: () => {},
    voice: null,
    send: (action, data) => sent.push({ action, ...data }),
    tr: (en) => en,
    $: (id) => (fields[id] ??= { value: "" }),
  };
  vm.createContext(page);
  vm.runInContext(fs.readFileSync("vibe/cli/robo/sorting.js", "utf8") + "\n" + source, page);
  page.window.roboAstraState({ configured: true });
  page.askAstra("Bread next", "text");
  const id = native[0].id;
  const result = (patch) => page.window.roboAstraResult({ id, ...patch });
  return { page, fields, sent, native, id, result };
}
test("a delayed order survives exactly its verified review stop without starting motion", () => {
  const { page, sent, id, result } = modelSession();
  assert.equal(sent.find((e) => e.action === "review").review_id, id);
  Object.assign(page.latest, {
    status: "stopped",
    revision: 2,
    review_id: id,
    done: ["can"],
    item: "milk",
    frame: 99,
  });
  result({
    ok: true,
    text: JSON.stringify({
      action: "sort",
      order: ["can", "bread", "milk", "cereal"],
      reply: "Bread next.",
    }),
  });
  assert.deepEqual(
    sent.filter((e) => e.action !== "note").map((e) => e.action),
    ["review", "propose"],
  );
  assert.equal(sent.at(-1).review_id, id);
  assert.equal(sent.at(-1).frame, 10);
});
test("cancelling a credential read releases review and ignores late progress and plans", () => {
  const { page, fields, sent, native, result } = modelSession();
  result({ stage: "credentials" });
  assert.match(fields.network.textContent, /Reading key file/);
  page.cancelAstra();
  assert.equal(native.at(-1).action, "cancel");
  assert.equal(sent.at(-1).action, "cancel_review");
  result({ stage: "network" });
  result({
    ok: true,
    text: JSON.stringify({
      action: "sort",
      order: ["can", "bread", "milk", "cereal"],
      reply: "Bread next.",
    }),
  });
  assert.equal(fields.network.textContent, "Cancelled");
  assert.equal(
    sent.some((e) => e.action === "propose"),
    false,
  );
});
test("expired, invalid, timeout and non-motion responses release review", () => {
  for (const mode of ["expired", "invalid", "timeout", "answer"]) {
    const { page, sent, result } = modelSession();
    if (mode === "expired")
      Object.assign(page.latest, { status: "stopped", revision: 2, review_id: "other" });
    result(
      mode === "timeout"
        ? { ok: false, code: "key_timeout", key_ms: 60000 }
        : { ok: true, text: mode === "invalid" ? "bad" : valid("answer") },
    );
    assert.equal(sent.filter((e) => e.action === "cancel_review").length, 1);
    assert.equal(
      sent.some((e) => e.action === "resume" || e.action === "propose"),
      false,
    );
  }
});

test("voice proposals carry the latest verified context and stay pending for confirmation", () => {
  const { page, sent, native } = modelSession();
  page.cancelAstra();
  const spoken = [];
  page.voice = { speak: (text) => spoken.push(text) };
  Object.assign(page.latest, { item: "milk", done: ["can"], image: "fresh" });
  page.askAstra("现在到哪了？下一件换成麦片", "voice");
  const q = native.at(-1);
  assert.deepEqual([...q.done], ["can"]);
  assert.deepEqual([...q.locked], ["can", "milk"]);
  assert.equal(q.image, "fresh");
  assert.equal(q.item, "milk");
  page.window.roboAstraResult({
    id: q.id,
    ok: true,
    text: JSON.stringify({
      action: "sort",
      order: ["can", "milk", "cereal", "bread"],
      reply: "已完成一件，建议下一件改为麦片。",
    }),
  });
  assert.equal(sent.at(-1).action, "propose");
  assert.match(spoken[0], /麦片.*Preview only/);
  assert.ok(!sent.some((e) => e.action === "resume" || e.action === "approve"));
});

test("an occluded goal uses only the verified relation and a visible blocker", () => {
  const frame = {targets:{red:[0,0,0.89],green:null},overlay:{},verified_on:["red","green"]};
  for(const plan of [{action:"pick",object:"green"},{action:"place_on",object:"green",support:"red"}]){
    assert.equal(context.validate(plan,frame),null);
    assert.ok(context.validate(plan,{...frame,verified_on:null}));
    assert.ok(context.validate(plan,{...frame,targets:{}}));
  }
  for(const action of ["swap","resume"]){
    assert.ok(context.parse(valid(action)).plan);
    assert.ok(context.validate({action},frame));
  }
});
test("a correction cannot use a stale frame or a different stop receipt",()=>{
  context.deferAstra({id:"fix",task:"t",afterFrame:60,afterRevision:3});
  context.confirmStop({revision:4,frame:62});
  assert.equal(context.takeAfterStop({status:"stopped",revision:4,frame:62},"t"),null);
  assert.equal(context.takeAfterStop({status:"stopped",revision:4,frame:63},"t").id,"fix");
});

test("mixed correction waits for STOP ACK and sends the entire request with the post-stop image", () => {
  const {page, fields, sent, native} = modelSession();
  page.cancelAstra(false);
  sent.length = native.length = 0;
  fields.model = {value:"astra"};
  page.setDraft = () => {};
  Object.assign(page.latest,{goal:"place_on",requested_goal:"place_on",requested_object:"red",image:"old"});
  const script=fs.readFileSync("vibe/cli/robo/live.js","utf8");
  vm.runInContext(script.slice(script.indexOf("function dispatch("),script.indexOf("\n}",script.indexOf("function dispatch("))+2),page);
  const text="等等，我说反了，应该是绿色在上面。";
  page.dispatch({action:"stop",correction:true},text,"text");
  assert.equal(sent[0].action,"stop");
  assert.equal(sent[0].correction,true);
  assert.equal(native.length,0);
  page.confirmAstraStop({frame:12,revision:2,text:"Operator stop"});
  Object.assign(page.latest,{frame:13,revision:2,status:"stopped",image:"after",requested_goal:null,requested_object:null});
  page.requestAstra(page.takeAstraAfterStop(page.latest,"desk"));
  assert.equal(native.length,1);
  assert.equal(native[0].prompt,text);
  assert.equal(native[0].image,"after");
  assert.equal(native[0].taskState.goal,null);
  assert.ok(!sent.some(e=>e.action==="resume"));
});

test("exchange preview retains ordered, strictly checked follow-up goals", () => {
  const exchange = JSON.parse(valid("swap"));
  const placement = {action:"place_on",object:"green",support:"red"};
  const parse = after => context.parse(JSON.stringify({...exchange, after}));
  assert.equal(parse([placement]).plan.after[0].object,"green");
  for(const after of [[],[null],[{...placement, object:"red"}],[{...placement, action:"run"}],[{...placement,x:1}]])
    assert.ok(parse(after).error);
});
test("stopped exchange reports the actual active block, with no placeholder swap color",()=>{
  const {page,native} = modelSession();
  page.cancelAstra(false);
  Object.assign(page.latest,{goal:"place",requested_goal:"swap",object:"green",requested_object:"red",status:"stopped",interrupted_phase:"approach",stage:2,stages:3});
  page.askAstra("Which block?", "text");
  const state=native.at(-1).taskState;
  assert.equal(state.current_object,"green");
  assert.equal(state.requested_object,null);
  assert.equal(state.interrupted_phase,"approach");
});

test("withdrawal invalidates a delayed answer, retries and prior plan context", () => {
  const { page, fields, native } = modelSession();
  page.cancelAstra(false);
  Object.assign(page.latest, { goal: "place_on", status: "preview", order: null, item: null });
  const wire = [];
  Object.assign(page, { pending:false, revision:1, WebSocket:{OPEN:1},
    ws:{readyState:1,send:msg=>wire.push(JSON.parse(msg))} });
  const live=fs.readFileSync("vibe/cli/robo/live.js","utf8");
  vm.runInContext(live.slice(live.indexOf("function send("),live.indexOf("function dispatch(")),page);
  page.askAstra("Reverse this stack", "text");
  const id = native.at(-1).id;
  page.send("cancel_preview",{source:"text", frame:10});
  assert.equal(fields.go.disabled,true);
  assert.equal(native.at(-1).action,"cancel");
  const count = wire.length;
  page.window.roboAstraResult({id,ok:true,text:valid("stack")});
  page.retryAstra();
  assert.equal(wire.length,count);
  assert.equal(wire.at(-1).action,"cancel_preview");
  Object.assign(page.latest, { goal:"none",status:"cancelled",revision:2,plan_id:2 });
  page.askAstra("Are both blocks on the table?","text");
  const query = native.at(-1);
  assert.equal(query.history.length,0);
  assert.equal(query.taskState.current_object,null);
  assert.equal(query.taskState.goal,null);
  page.window.roboAstraResult({id,ok:true,text:valid("stack")});
  page.window.roboAstraResult({id:query.id,ok:true,text:valid("answer")});
  assert.ok(wire.every(e=>["note","cancel_preview"].includes(e.action)));
});

test("Astra only imports on request and never sends an old key to a new endpoint", () => {
  const { page, native, fields } = modelSession();
  page.cancelAstra();
  const baseURL = "https://gateway.example/v1";
  page.window.roboAstraState({ configured: false, baseURL, mayImport: true });
  assert.equal(fields.importAstra.hidden, false);
  const count = native.length;
  fields.astraEndpoint.value = "https://other.example/v1";
  page.importAstraKey();
  assert.equal(native.length, count);
  fields.astraEndpoint.value = baseURL;
  page.importAstraKey();
  const request = native.at(-1);
  assert.equal(request.action, "import");
  assert.equal(request.baseURL, baseURL);
  assert.equal("apiKey" in request, false);
  page.window.roboAstraResult({ id: request.id, ok: true, configured: true, baseURL });
  assert.equal(fields.importAstra.hidden, true);
  assert.equal(fields.astraKey.value, "");
  page.window.roboAstraResult({ id: "clear-1", ok: true, configured: false, baseURL });
  assert.equal(fields.importAstra.hidden, true);
  assert.match(fields.astraStatus.textContent, /Add your API key/);
});
