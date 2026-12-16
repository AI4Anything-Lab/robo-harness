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
