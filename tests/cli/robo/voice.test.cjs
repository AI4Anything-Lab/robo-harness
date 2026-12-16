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
  const env = {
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
  vm.runInNewContext(source, env);
  const element = (id) => (buttons[id] ??= { value: "ek_offline", setAttribute() {} });
  const frame = { time: 1, frame: 1, phase: "idle", status: "ready", checks: {}, image: "same" };
  const voice = env.makeVoice({
    element,
    getFrame: () => frame,
    send: (_, data) => history.push(data),
    dispatch: (cmd, text, source, partial) => {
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
    assert.equal(env.intent(text, true).action, "stack");
  }
  assert.equal(env.intent("悬停在 2 号上方", true).target, "green");
  for (const text of [
    "把二号叠到一号上",
    "stack block 13 on block 2",
    "把一号叠到二号上？",
    "不要执行",
    "hover over green then stack",
    "放这里然后堆叠",
  ])
    assert.ok(!["stack", "place", "hover", "resume"].includes(env.intent(text, true)?.action));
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
