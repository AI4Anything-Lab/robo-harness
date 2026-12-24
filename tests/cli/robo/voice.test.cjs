// Run with node --test tests/cli/robo/voice.test.cjs. No audio or network.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const source = fs.readFileSync(path.resolve(__dirname, "../../../vibe/cli/robo/voice.js"), "utf8");
async function fixture() {
  const messages = [],
    commands = [],
    history = [],
    requests = [],
    buttons = {};
  let dc, speaker;
  const played = [],
    turns = [],
    states = [];
  const env = {
    cancelled: 0,
    cancelAstra() {
      env.cancelled++;
    },
    SpeechSynthesisUtterance: class {
      constructor(text) {
        this.text = text;
      }
    },
    speechSynthesis: {
      speak(line) {
        played.push(line.text);
        line.onstart();
      },
      cancel() {
        played.push(null);
      },
    },
    Audio: class {
      constructor() {
        speaker = this;
      }
      pause() {}
    },
    AbortController,
    RTCPeerConnection: class {
      createDataChannel() {
        return (dc = {
          readyState: "open",
          bufferedAmount: 0,
          send: (s) => messages.push(JSON.parse(s)),
          close() {},
        });
      }
      async createOffer() {
        return { sdp: "offline" };
      }
      async setLocalDescription() {}
      async setRemoteDescription() {}
      close() {}
    },
    navigator: {
      mediaDevices: {
        getUserMedia: async () => ({ getAudioTracks: () => [], getTracks: () => [] }),
      },
    },
    fetch: async () => ({ ok: true, text: async () => "offline" }),
    document: { documentElement: { lang: "zh-CN" } },
    window: {
      webkit: { messageHandlers: { dictation: { postMessage: (r) => requests.push(r) } } },
    },
  };
  env.window.speechSynthesis = env.speechSynthesis;
  vm.runInNewContext(source, env);
  const element = (id) => (buttons[id] ??= { value: "ek_offline", setAttribute() {} });
  const frame = { time: 1, frame: 1, phase: "idle", status: "ready", checks: {}, image: "same" };
  const voice = env.makeVoice({
    element,
    getFrame: () => frame,
    send: (_, data) => history.push(data),
    onState: (state) => states.push(state),
    dispatch: (cmd, text, source, partial, continuous) => {
      if (!partial) turns.push({ text, source, continuous });
      if (cmd) commands.push({ ...cmd, partial });
    },
    say() {},
    tr: (en) => en,
  });
  await element("rtc").onclick();
  dc.onopen();
  const emit = (type, data = {}) => dc.onmessage({ data: JSON.stringify({ type, ...data }) });
  emit("session.updated");
  function question(id) {
    emit("input_audio_buffer.speech_started", { item_id: id });
    emit("conversation.item.input_audio_transcription.completed", {
      item_id: id,
      transcript: "有什么变化",
    });
    return {
      id,
      metadata: messages.findLast((m) => m.type === "response.create").response.metadata,
    };
  }
  return {
    emit,
    question,
    messages,
    history,
    commands,
    speaker,
    voice,
    frame,
    dc,
    requests,
    buttons,
    env,
    played,
    turns,
    states,
  };
}

test("cancelled creation, audio, and text cannot displace the current reply", async () => {
  const { emit, question, messages, history, speaker, voice } = await fixture();
  const old = question("old");
  const fresh = question("fresh");
  emit("response.created", { response: fresh });
  emit("response.created", { response: old });
  assert.ok(messages.some((m) => m.type === "response.cancel" && m.response_id === "old"));
  emit("output_audio_buffer.started", { response_id: "old" });
  assert.equal(speaker.muted, true);
  emit("output_audio_buffer.started", { response_id: "fresh" });
  emit("output_audio_buffer.stopped", { response_id: "old" });
  assert.equal(speaker.muted, false);
  for (const id of ["old", "fresh", "fresh"])
    emit("response.output_audio_transcript.done", { response_id: id, transcript: id });
  assert.deepEqual(
    history.filter((h) => h.source === "system").map((h) => h.text),
    ["fresh"],
  );
  voice.interrupt();
  assert.equal(speaker.muted, true);
  assert.ok(messages.some((m) => m.type === "response.cancel" && m.response_id === "fresh"));
});
test("static speech turns share one image and state changes survive backpressure", async () => {
  const { question, voice, messages, frame, dc } = await fixture();
  question("a");
  question("b");
  const images = () =>
    messages.flatMap((m) => m.item?.content ?? []).filter((c) => c.type === "input_image");
  assert.equal(images().length, 1);
  voice.observe({ ...frame, status: "preview" });
  assert.equal(images().length, 1);
  assert.match(messages.at(-1).item.content[0].text, /preview/);
  dc.bufferedAmount = 200000;
  const fresh = { ...frame, time: 4, image: "new" };
  voice.observe(fresh);
  assert.equal(images().length, 1);
  dc.bufferedAmount = 0;
  voice.observe(fresh);
  assert.equal(images().length, 2);
});
test("interim stop wins over late final, only affirmative numbered commands run", async () => {
  const { env, emit, commands, messages } = await fixture();
  emit("input_audio_buffer.speech_started", { item_id: "one" });
  emit("conversation.item.input_audio_transcription.delta", { item_id: "one", delta: "停" });
  emit("conversation.item.input_audio_transcription.completed", {
    item_id: "one",
    transcript: "继续",
  });
  assert.deepEqual(
    commands.map((c) => c.action),
    ["stop"],
  );
  assert.ok(!messages.some((m) => m.type === "response.create"));
  for (const text of ["把 1 号叠到 2 号上", "把一号放在二号上", "stack block 1 on block 2"]) {
    assert.equal(env.intent(text, false).action, "preview");
    assert.equal(
      env.intent(text, true).action,
      text.includes("放在") ? "place_on" : "stack",
    );
  }
  assert.equal(env.intent("悬停在 2 号上方", true).target, "green");
  assert.equal(
    JSON.stringify(env.intent("拿起 1 号", true)),
    JSON.stringify({ action: "pick", object: "red" }),
  );
  assert.equal(
    JSON.stringify(env.intent("把 2 号放到 1 号上", true)),
    JSON.stringify({ action: "place_on", object: "green", support: "red" }),
  );
  assert.equal(
    JSON.stringify(env.intent("把 1 号放到 2 号上", true)),
    JSON.stringify({ action: "place_on", object: "red", support: "green" }),
  );
  assert.equal(
    JSON.stringify(env.intent("把 2 号放到 1 号上", false)),
    JSON.stringify({ action: "preview", object: "green", support: "red", goal: "place_on" }),
  );
  assert.equal(env.intent("把二号叠到一号上", true).action, "place_on");
  for (const text of [
    "stack block 13 on block 2",
    "把一号叠到二号上？",
    "不要执行",
    "hover over green then stack",
    "放这里然后堆叠",
  ])
    assert.ok(!["stack", "place", "hover", "pick", "place_on", "resume"].includes(env.intent(text, true)?.action));
});
test("a pointer can overrule pending Mac dictation and a correction only previews", async () => {
  const { env, buttons, requests, commands, voice } = await fixture();
  buttons.dictate.onclick();
  const id = requests.at(-1).id;
  env.window.roboDictation(id, "partial", "把一号叠到二号上");
  env.window.roboDictation(id, "final", "换成二号");
  assert.equal(commands.at(-1).target, "green");
  buttons.dictate.onclick();
  const next = requests.at(-1).id;
  voice.interrupt();
  env.window.roboDictation(next, "final", "执行");
  assert.deepEqual(
    commands.map((x) => x.action),
    ["preview", "preview"],
  );
});

async function conversation() {
  const f = await fixture();
  f.buttons.continuous.onclick();
  const { id, mode } = f.requests.at(-1);
  assert.equal(mode, "continuous");
  const signal = (n, state, text) => f.env.window.roboDictation(id, state, text, n);
  signal(0, "listening");
  assert.equal(f.states.at(-1), "waiting");
  return { ...f, signal };
}
test("onset cuts playback and inference before text, only the newest final is dispatched", async () => {
  const { voice, played, signal, turns, requests, env, states } = await conversation();
  voice.speak("Checking your plan");
  const before = env.cancelled;
  signal(1, "speech");
  assert.deepEqual(played, ["Checking your plan", null]);
  assert.equal(env.cancelled, before + 1);
  signal(1, "partial", "现在到哪了");
  signal(1, "pause");
  signal(1, "partial", "现在到哪了下一件");
  signal(1, "finishing");
  voice.speak("stale");
  assert.equal(played.length, 2);
  signal(2, "speech");
  signal(1, "final", "执行");
  signal(1, "speech");
  signal(1, "partial", "停");
  assert.equal(turns.length, 0);
  const text = "现在到哪了？下一件换成牛奶";
  signal(2, "final", text);
  signal(2, "final", text);
  assert.deepEqual(turns, [{ text, source: "voice", continuous: true }]);
  assert.equal(states.at(-1), "waiting");
  signal(3, "speech");
  signal(3, "final", "为什么先拿罐头？");
  assert.equal(turns.length, 2);
  assert.equal(requests.length, 1);
});
test("Run keeps conversation open, explicit stop invalidates the whole session", async () => {
  const { voice, requests, signal, turns, commands } = await conversation();
  signal(1, "speech");
  voice.confirmRun();
  signal(1, "final", "执行");
  signal(2, "speech");
  signal(2, "final", "别说了");
  assert.equal(turns.length, 0);
  assert.equal(requests.length, 1);
  signal(3, "speech");
  signal(3, "partial", "停");
  signal(3, "final", "继续");
  assert.equal(requests.at(-1).action, "cancel");
  assert.deepEqual(
    commands.map((c) => c.action),
    ["stop"],
  );
});
test("no audio echo loop and no transcript after disconnect, denial or session replacement", async () => {
  for (const reason of ["close", "denied", "idle", "restart"]) {
    const { signal, buttons, voice, turns, states } = await conversation();
    voice.speak("我正在看当前的分拣进度。");
    signal(1, "speech");
    signal(1, "final", "我正在看当前的分拣进度");
    signal(2, "speech");
    if (reason === "close") voice.close();
    else if (reason === "restart") buttons.dictate.onclick();
    else signal(2, reason);
    signal(2, "final", "把一号叠到二号上");
    assert.equal(turns.length, 0);
    if (reason !== "restart") assert.equal(states.at(-1), null);
  }
});
test("only clear interruptions take priority over model understanding", async () => {
  const { env } = await fixture();
  for (const words of [
    "不要先抓面包，牛奶放最后",
    "为什么停了",
    "别把面包放最后",
    "不要停",
    "do not stop",
    "what did you stop for?",
  ])
    assert.notEqual(env.intent(words, true)?.action, "stop", words);
  for (const words of ["停", "马上停下来", "暂停", "请停下", "stop now", "别动", "别说了，停"])
    assert.equal(env.intent(words, true).action, "stop", words);
  for (const words of ["别说了", "stop talking", "停止播报"])
    assert.equal(env.intent(words, true).action, "quiet", words);
});

test("dispatch uses local telemetry for a whole question and forwards mixed requests intact", () => {
  const file = (name) =>
    fs.readFileSync(path.resolve(__dirname, "../../../vibe/cli/robo", name), "utf8");
  const sent = [],
    panels = [],
    questions = [];
  const elements = { model: { value: "astra" }, planOnly: { checked: false } };
  const env = {
    latest: {
      goal: "sort",
      status: "running",
      done: ["can"],
      order: ["can", "milk", "bread", "cereal"],
      phase: "lift",
    },
    setDraft() {},
    say() {},
    voice: null,
    showWorkspace: (open) => panels.push(open),
    label: (x) => x,
    sortNames: (x) => x.join(" "),
    tr: (en) => en,
    $: (id) => elements[id],
    send: (action, fields) => sent.push({ action, ...fields }),
    askAstra: (text) => questions.push(text),
  };
  vm.createContext(env);
  const live = file("live.js"),
    workspace = file("workspace.js");
  vm.runInContext(
    source +
      "\n" + file("sorting.js") + "\n" +
      workspace.slice(
        workspace.indexOf("function statusAnswer"),
        workspace.indexOf("function studio("),
      ) +
      live.slice(live.indexOf("function dispatch("), live.indexOf("function transform(")),
    env,
  );
  const hear = (text) => env.dispatch(env.intent(text, true), text, "voice", false, true);
  hear("现在到哪了？");
  assert.match(sent.at(-1).text, /1\/4/);
  assert.equal(questions.length, 0);
  const mixed = [
    "现在到哪了？下一件换成牛奶",
    "进度怎么样，别先拿麦片",
    "为什么先拿面包？",
    "what is the status and can you move bread next?",
  ];
  mixed.forEach(hear);
  assert.deepEqual(questions, mixed);
  assert.ok(sent.every((s) => s.action === "note"));
  env.latest.goal = "stack";
  env.latest.frame = 8;
  elements.plan = {textContent:"Red on green"};
  hear("你现在正在做什么？");
  assert.match(sent.at(-1).text, /Red on green.*lift.*F8/);
  env.latest.phase = "lower";
  env.latest.frame = 19;
  hear("请问机械臂目前在干什么？");
  assert.match(sent.at(-1).text, /lower.*F19/);
  const correction = "你现在正在做什么？改成绿色在上面。";
  hear(correction);
  assert.deepEqual(questions,[...mixed,correction]);
  const conditional="如果目标已经满足，告诉我就好，别动。否则把绿块叠在红块上。";
  env.latest.status="passed";
  hear(conditional);
  assert.equal(questions.at(-1),conditional);
  env.latest.status="running";
  hear(conditional);
  assert.equal(sent.pop().action,"stop");
  env.latest.status="ready";
  hear("急停！");
  assert.equal(sent.pop().action,"stop");
  elements.model.value = "";
  hear("把一号叠到二号上");
  assert.deepEqual(panels, []);
  Object.assign(env.latest, {status:"preview", requested_goal:"stack", plan_id:1});
  hear("继续");
  assert.deepEqual(panels, [true]);
  assert.deepEqual(
    sent.filter((s) => s.action !== "note").map((s) => s.action),
    ["preview"],
  );
});

test("partial stop may become a request to silence speech without cancelling the session", async () => {
  for (const [prefix, whole] of [
    ["停", "停止播报"],
    ["停止", "停止播报"],
    ["stop", "stop talking"],
    ["stop", "stop speaking"],
    ["please stop", "please stop speaking"],
  ]) {
    const { signal, requests, commands, turns, states } = await conversation();
    signal(1, "speech");
    signal(1, "partial", prefix);
    for (let n = prefix.length + 1; n < whole.length; n++) signal(1, "partial", whole.slice(0, n));
    signal(1, "partial", whole);
    signal(1, "final", whole);
    assert.deepEqual(commands, [], whole);
    assert.equal(requests.length, 1);
    assert.equal(states.at(-1), "waiting");
    signal(2, "speech");
    signal(2, "final", "现在到哪了");
    assert.equal(turns.length, 1);
  }
});

test("unambiguous stop is immediate, ambiguous speech cannot be rushed by a short pause", async () => {
  for (const cmd of ["急停", "停下", "别动", "stop now", "emergency stop"]) {
    const { signal, commands, requests } = await conversation();
    signal(1, "speech");
    signal(1, "partial", cmd);
    assert.equal(commands.at(-1)?.action, "stop", cmd);
    assert.equal(requests.at(-1).action, "cancel", cmd);
    signal(1, "final", "执行");
    assert.equal(commands.length, 1);
  }
  for (const cmd of ["停", "停止", "stop", "请停止"]) {
    const { signal, commands } = await conversation();
    signal(1, "speech");
    signal(1, "partial", cmd);
    signal(1, "pause");
    assert.equal(commands.length, 0);
    signal(1, "final", cmd);
    assert.equal(commands.at(-1)?.action, "stop", cmd);
  }
});

test("an unfinished stop cannot leak into a replacement turn or suppress a real stop", async () => {
  const { signal, commands, turns } = await conversation();
  signal(1, "speech");
  signal(1, "partial", "停");
  signal(2, "speech");
  signal(1, "final", "停");
  signal(2, "final", "现在到哪了");
  assert.equal(commands.length, 0);
  assert.equal(turns.length, 1);
  signal(3, "speech");
  signal(3, "partial", "停");
  signal(3, "partial", "停止分拣");
  assert.equal(commands.at(-1).action, "stop");
});

test("a revised interim motion cannot override an unresolved stop", async () => {
  for (const [prefix, later] of [
    ["停", "执行"],
    ["stop", "continue"],
    ["停止", "堆叠"],
  ]) {
    const { signal, commands } = await conversation();
    signal(1, "speech");
    signal(1, "partial", prefix);
    signal(1, "partial", later);
    signal(1, "final", later);
    assert.deepEqual(
      commands.filter((c) => !c.partial).map((c) => c.action),
      ["stop"],
    );
  }
});

test("preview constraints are contextual and explicit stops win", () => {
  const sent = [], asked = [];
  const env = {
    latest: { status: "ready", goal: "stack", frame: 1 },
    setDraft() {}, statusAnswer: () => null,
    $: () => ({value: "astra"}),
    askAstra: text => asked.push(text),
    send: (action, data) => sent.push({ action, ...data }),
  };
  vm.createContext(env);
  const live=fs.readFileSync("vibe/cli/robo/live.js","utf8");
  vm.runInContext(source + "\n" + live.slice(live.indexOf("function dispatch("),live.indexOf("function transform(")),env);
  const submit=text=>env.dispatch(env.intent(text,true),text,"text");
  for (const text of ["只预览把红色叠到绿色上，先不要执行。","先不要执行，只预览把2号放在1号上。","Preview the stack, do not execute."]) {
    env.latest.status="ready";
    submit(text);
    assert.equal(asked.at(-1),text);
    env.latest.status="running";
    submit(text);
    assert.equal(sent.pop().action,"stop");
  }
  env.latest.status="preview";
  for (const text of ["取消刚才的计划，保持原样。","请把当前方案撤销","撤回上一个预览","discard the pending plan","Cancel the preview"]) {
    submit(text);
    assert.equal(sent.pop()?.action,"cancel_preview",text);
    env.latest.status="running";
    submit(text);
    assert.equal(sent.pop()?.action,"stop",text);
    env.latest.status="preview";
  }
  for (const text of ["不用取消计划","需要取消计划吗？","do not cancel the plan"])
    assert.notEqual(env.intent(text,true)?.action,"cancel_preview");
  for (const text of ["预览一下，急停！","停下！","stop now","请立刻停，先不要执行预览"]) {
    submit(text);
    assert.equal(sent.pop()?.action,"stop",text);
  }
});

test("only affirmative complete commands can authorize local movement or a preview", async () => {
  const { env, buttons, requests, commands } = await fixture();
  for (const text of [
    "不要拿起红块", "Don't pick up the red block", "不要把红块放到绿块上", "别拿起2号",
    "千万不要把2号叠到1号上", "禁止抓住红块", "请别把红块移到绿色方块上",
    "Don’t pick up block 2", "Never stack red on green", "Do not preview picking up green",
    "Preview without picking up the red block", "不要预览拿起红块", "拿起红块还是绿块",
    "帮我看看能不能拿起红块", "拿起红块吗", "What if I pick up red", "pick up red?",
    "if safe pick up green", "pick up red then stop", "pick up block 12", "拿起11号",
    "I said pick up red", "red on green", "把红块放在绿块上然后拿起红块",
  ]) {
    for (const final of [false, true])
      assert.ok(!["stack","pick","place_on","hover","place","resume","preview"].includes(env.intent(text, final)?.action), text);
  }
  for (const text of ["拿起1号并保持", "请抓住红色方块", "把红块拿起来", "Please pick up block 1"])
    assert.deepEqual({...env.intent(text, true)}, {action:"pick", object:"red"}, text);
  for (const text of ["Preview picking up the green block", "Preview picking up block 2",
    "Preview pick up the green block", "Preview picking up block 2 without executing",
    "Preview picking up green without execution", "只预览拿起二号，先不要执行"]) {
    const cmd = env.intent(text, true);
    assert.equal(cmd?.action, "preview", text);
    assert.equal(cmd?.goal, "pick", text);
    assert.equal(cmd?.object, "green", text);
    if (/without|不要/.test(text)) assert.equal(cmd?.previewOnly, true, text);
  }
  buttons.dictate.onclick();
  const id = requests.at(-1).id;
  env.window.roboDictation(id, "partial", "别拿起2号");
  env.window.roboDictation(id, "final", "别拿起2号");
  assert.ok(commands.every(c => !["preview", "pick", "place_on", "stack"].includes(c.action)));
});

test("chat names the measured object and applies the actual verification rule in both languages", () => {
  const workspace = fs.readFileSync("vibe/cli/robo/workspace.js", "utf8");
  const feedback = fs.readFileSync("vibe/cli/robo/feedback.js", "utf8");
  for (const zh of [true, false]) {
    const messages = [];
    const env = { tr: (en, cn) => zh ? cn : en, message: line => messages.push(line) };
    vm.runInNewContext(feedback.slice(0, feedback.indexOf("function setDraft")) +
      workspace.slice(workspace.indexOf("function chatEvent"), workspace.indexOf("function studio(")), env);
    const ask = (goal, extra = {}) => {
      env.latest = { goal, object: "green", support: "red", ...extra };
      return env.statusAnswer(zh ? "验收标准" : "What are the verification criteria?");
    };
    const green = env.targetName("green"), red = env.targetName("red");
    for (const color of ["green","red"]) {
      env.chatEvent({kind: "preview", text: "place", object: color});
      assert.ok(messages.pop().includes(env.targetName(color)));
      env.chatEvent({kind: "preview", text: "place", held: color});
      assert.ok(messages.pop().includes(env.targetName(color)));
    }
    const line = ask("stack", {checks:{criterion:"observed_object_on_support", object:"green", support:"red"}});
    assert.ok(line.includes(green) && line.indexOf(red) > line.indexOf(green));
    assert.match(line, /25.*90/);
    assert.doesNotMatch(line, /20/);
    assert.match(ask("pick"), /75.*25/);
    assert.match(ask("hover"), /100/);
    assert.match(ask("place"), /25/);
    assert.match(ask("place",{requested_goal:"swap"}), /Both|两个/);
    assert.match(ask("place_on",{requested_goal:"stack"}), /20/);
    assert.doesNotMatch(ask("none"), /20/);
    assert.match(ask("sort"), /20/);
  }
});

test("Run needs an active preview or interruption and respects manual confirmation", () => {
  const sent = [], panels = [], elements = {model:{value:""},planOnly:{checked:false}};
  const env = {
    latest:{goal:"stack",status:"ready",plan_id:0,frame:1}, voice:null,
    $: id => elements[id] ??= {}, tr: en=>en, setDraft(){}, say(){},
    label: x => x, targetName: x => x,
    showWorkspace: open => panels.push(open),
    send: (action, data)=>sent.push({...data,action}),
  };
  const live=fs.readFileSync("vibe/cli/robo/live.js","utf8");
  const workspace=fs.readFileSync("vibe/cli/robo/workspace.js","utf8");
  vm.runInNewContext(
    source + "\n" +
    workspace.slice(workspace.indexOf("function statusAnswer"), workspace.indexOf("function studio(")) +
    live.slice(live.indexOf("function dispatch("), live.indexOf("function transform(")), env,
  );
  function submit(text, origin="text") {
    sent.length=0;
    env.dispatch(env.intent(text,true),text,origin);
    return sent.filter(x=>x.action!=="note");
  }
  for(const origin of ["text","voice","realtime"]) {
    for(const words of ["执行","run","继续","resume"]) assert.deepEqual(submit(words,origin),[]);
    assert.match(sent.at(-1).text,/preview/i);
  }
  Object.assign(env.latest,{status:"preview",goal:"pick",requested_goal:"pick",plan_id:7,targets:{red:[0.1,0.2,0.3]}});
  assert.deepEqual(submit("进度"),[]);
  for (const words of [
    "我没让你拿起红块", "我没有叫你抓绿块", "我从未要求你拿起2号", "不是这个计划",
    "我没说要执行", "不是红块", "不对，换另一个", "算了", "拿起红块还是绿块",
    "I didn’t ask you to pick up red", "I never asked for that", "No, I meant green",
    "Wrong block", "I didn't say that", "pick red or green", "not that one",
  ]) {
    assert.equal(submit(words, "voice")[0]?.action, "cancel_preview", words);
  }
  for (const words of ["验收标准", "进度", "What is the status?", "红块在哪里？"])
    assert.deepEqual(submit(words), [], words);
  Object.assign(env.latest, {goal:"sort", manual:true, status:"ready"});
  assert.equal(env.canConfirm(env.latest), false);
  Object.assign(env.latest, {goal:"pick", manual:false, status:"preview"});
  for(const words of ["Preview picking up the red block without executing it","Preview picking up block 1, do not execute it"]){
    const [plan]=submit(words);
    assert.equal(plan.action,"preview");
    assert.equal(plan.goal,"pick");
    assert.equal(plan.object,"red");
  }
  elements.planOnly.checked=true;
  assert.deepEqual(submit("执行"),[]);
  assert.match(sent.at(-1).text,/Run/);
  assert.deepEqual(panels,[true]);
  elements.planOnly.checked=false;
  assert.equal(submit("执行")[0].plan_id,7);
  Object.assign(env.latest,{status:"stopped",interrupted_phase:"approach"});
  assert.equal(submit("continue")[0].action,"resume");
  assert.equal(submit("别拿起红块")[0].action,"cancel_preview");
  Object.assign(env.latest,{status:"passed",interrupted_phase:null});
  assert.deepEqual(submit("继续"),[]);
  env.switchView=()=>{};
  vm.runInNewContext(workspace.slice(workspace.indexOf('$("hover").onclick'),workspace.indexOf('$("choose").onclick')),env);
  for(const zh of [false,true]) {
    env.tr=(en,cn)=>zh?cn:en;
    elements.hover.onclick();
    const cmd=sent.at(-1);
    assert.equal(cmd.action,"preview");
    assert.equal(cmd.target,"green");
    assert.equal(cmd.goal,"hover");
    assert.equal(cmd.source,"button");
  }
});

test("running withdrawals revoke authority while a pause can resume", () => {
  const sent = [];
  const env = {
    latest: {goal:"pick", status:"running", frame:9}, voice:null,
    $: () => ({value:""}), setDraft() {}, statusAnswer: () => null,
    send: (action, fields) => sent.push({action, ...fields}),
  };
  const live = fs.readFileSync("vibe/cli/robo/live.js", "utf8");
  vm.runInNewContext(source + "\n" + live.slice(live.indexOf("function dispatch("), live.indexOf("function transform(")), env);
  for (const origin of ["text", "voice", "realtime"]) {
    for (const text of ["撤销当前预览", "取消任务", "Cancel the plan.", "停，改成拿绿块",
      "取消", "cancel", "Cancel this task", "撤回当前指令", "Stop, pick up block 2 instead",
      "我没让你抓红块", "改成拿绿块", "pick up green instead"]) {
      sent.length = 0;
      env.dispatch(env.intent(text, true), text, origin);
      assert.equal(sent[0]?.action, "stop", text);
      assert.equal(sent[0]?.correction, true, text);
      assert.ok(sent.every(p => p.action === "stop" || p.action === "note"));
    }
    for (const text of ["停", "暂停", "stop", "pause", "stop now", "等等"]) {
      sent.length = 0;
      env.dispatch(env.intent(text, true), text, origin);
      assert.equal(sent[0]?.action, "stop", text);
      assert.ok(!sent[0].correction, text);
    }
  }
});

test("dictation preserves withdrawal when a running preview is cancelled", async () => {
  for (const text of ["Cancel the plan.", "取消任务", "停，改成拿绿块"]) {
    const { frame, commands, buttons, requests, env } = await fixture();
    frame.status = "running";
    buttons.dictate.onclick();
    const id = requests.at(-1).id;
    env.window.roboDictation(id, "final", text);
    assert.equal(commands.at(-1)?.action, "stop", text);
    assert.equal(commands.at(-1)?.correction, true, text);
  }
});

test("placement shorthand is confined to affirmative previews", () => {
  const env = {};
  vm.runInNewContext(source, env);
  for (const line of ["red on green", "placing red on green", "putting green on red",
    "Preview green on green", "Do not preview red on green", "Preview not putting red on green",
    "Preview red on green without moving the red block", "Preview putting green on red then run"])
    assert.ok(!["preview","place_on","stack","resume"].includes(env.intent(line,true)?.action), line);
});
