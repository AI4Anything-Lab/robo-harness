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
test("cancelling a Keychain wait releases review and ignores late progress and plans", () => {
  const { page, fields, sent, native, result } = modelSession();
  result({ stage: "keychain" });
  assert.match(fields.network.textContent, /Keychain/);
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
