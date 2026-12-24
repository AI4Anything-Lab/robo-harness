// Exercise the shipped composer, including serialisation, with no robot or network.
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = name => fs.readFileSync(path.resolve(__dirname, "../../../vibe/cli/robo/" + name + ".js"), "utf8");
const live = source("live"), workspace = source("workspace");
const form = {}, elements = {}, packets = [];
const env = {
  document: {querySelector: () => form}, $: id => elements[id] ??= {},
  ws: { readyState: 1, send: data => packets.push(JSON.parse(data)) }, WebSocket: {OPEN: 1},
  tr: en => en, pending: false, offline: false, library: null, voice: null,
  setDraft() {}, override() {}, syncComposer() {}, cancelAstra() {}, resetAstraConversation() {},
  say() {}, showWorkspace() {}, revision: 0, label: x => x,
};
vm.runInNewContext([
  source("voice"), source("sorting"),
  workspace.slice(workspace.indexOf("function statusAnswer"), workspace.indexOf("function studio(")),
  live.slice(live.indexOf("function send("), live.indexOf("function transform(")),
  live.slice(live.indexOf('document.querySelector("form").onsubmit'), live.indexOf('window.addEventListener("pagehide"')),
].join("\n"), env);
const rows = JSON.parse(fs.readFileSync(0, "utf8"));
const result = rows.map(({text, planOnly = false, status = "ready", frame = 1, revision = 0, state = {}}) => {
  env.latest = {frame, status, goal: "stack", ...state};
  env.revision = revision;
  elements.words = {value:text};
  elements.planOnly = {checked:planOnly};
  form.onsubmit({preventDefault() {}});
  return packets.splice(0);
});
process.stdout.write(JSON.stringify(result));
