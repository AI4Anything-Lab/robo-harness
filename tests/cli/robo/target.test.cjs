const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

test("the first available 3D pin after reset belongs to the fresh frame", () => {
  const read = (name) =>
    fs.readFileSync(path.resolve(__dirname, "../../../vibe/cli/robo", name), "utf8");
  const live = read("live.js"),
    feedback = read("feedback.js");
  const sent = [],
    fields = {};
  const f = (id) => (fields[id] ??= { style: {}, classList: { toggle() {} }, setAttribute() {} });
  const env = {
    $: f,
    offline: false,
    recording: false,
    pending: false,
    latest: null,
    voice: { interrupt() {}, observe() {} },
    panel() {},
    busy: () => false,
    targetName: (n) => n,
    setDraft() {},
    tr: (en) => en,
    send: (action, cmd) => sent.push({ action, ...cmd }),
    scene: { update() {} },
    imageId: 0,
    Image: class {},
  };
  vm.runInNewContext(
    feedback.slice(feedback.indexOf("function select3D"), feedback.indexOf("let sample,")) +
      live.slice(live.indexOf("function display("), live.indexOf("function proof(")),
    env,
  );
  const frame = (n) => ({
    frame: n,
    poses: [],
    locked: false,
    targets: { green: [1, 1, 1] },
    image: "",
    overlay: {},
    status: "ready",
  });
  const old = frame(3),
    fresh = frame(4);
  env.display(old);
  env.projectLabels(old, null, [22, 33]);
  const pin = f("pinGreen"),
    priorClick = pin.onclick;
  env.display(fresh);
  assert.ok(pin.hidden || pin.disabled, "a pin for a stale pose must not be interactive");
  env.projectLabels(old, null, [22, 33]);
  assert.ok(pin.hidden || pin.disabled);
  priorClick();
  assert.equal(sent.length, 0);
  env.projectLabels(fresh, null, [24, 35]);
  assert.equal(pin.hidden, false);
  assert.equal(pin.disabled, false);
  pin.onclick();
  assert.equal(sent.length, 1);
  assert.equal(sent[0].frame, 4);
});
