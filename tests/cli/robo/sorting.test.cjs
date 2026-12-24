const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const {spawnSync} = require("node:child_process");
const path = require("node:path");
const root = path.resolve(__dirname, "../../..");
const page = {};
vm.createContext(page);
vm.runInContext(fs.readFileSync(path.join(root, "vibe/cli/robo/sorting.js"), "utf8"), page);
const state = {goal:"sort", status:"ready", frame:1, revision:0, plan_id:0, phase_id:0, proposal_id:0,
  done:[], order:["can","milk","bread","cereal"], manual:true};
const cases = [
  ["下一件不要麦片", null], ["下一件不是面包，是牛奶", null],
  ["麦片最后，牛奶下一件", ["milk","can","bread","cereal"]],
  ["下一件牛奶，麦片最后", ["milk","can","bread","cereal"]],
  ["Can you put milk next?", ["milk","can","bread","cereal"]],
  ["Can you put the can last?", ["milk","bread","cereal","can"]],
  ["下一件麦片", ["cereal","can","milk","bread"]],
  ["cereal next", ["cereal","can","milk","bread"]],
  ["can", ["can","milk","bread","cereal"]],
  ["can last", ["milk","bread","cereal","can"]],
  ["cereal last and milk next", ["milk","can","bread","cereal"]],
  ["麦片 → 牛奶 → 面包 → 罐头", ["cereal","milk","bread","can"]],
  ...["Don't put cereal next", "下一件别拿麦片", "不要按麦片、牛奶、面包、罐头排序", "如果牛奶可见就先拿牛奶",
    "If possible, milk next", "Is milk next?", "Why is the can last?", "Can you put milk next, but not bread?",
    "下一件牛奶，下一件麦片", "牛奶下一件，牛奶最后", "罐头、罐头、面包、麦片", "麦片最后，牛奶下一件，面包下一件",
    "麦片最后，牛奶不要下一件", "下一件牛奶或麦片", "constructor", "__proto__", "cow next", "milk next;", "can you", "奶", "", "牛奶".repeat(210)]
    .map(text => [text,null]),
];
for (const [text, expected] of cases) test("sorting clause: " + text.slice(0,70), () => {
  assert.deepEqual(JSON.parse(JSON.stringify(page.parseOrder(text,state))), expected);
});
test("the shipped form never sends a proposal for unclear sorting requests or executes one", () => {
  const result = spawnSync(process.execPath, [path.join(__dirname, "live-form.cjs")], {
    input:JSON.stringify(cases.map(([text])=>({text, state}))), encoding:"utf8",
  });
  assert.equal(result.status,0,result.stderr);
  JSON.parse(result.stdout).forEach((packets,i)=>{
    const proposal = packets.find(p=>p.action==="propose");
    assert.deepEqual(proposal?.order ?? null, cases[i][1], cases[i][0]);
    assert.ok(packets.every(p=>!["approve","resume","stack","pick"].includes(p.action)));
    if (!cases[i][1] && cases[i][0].trim()) assert.match(packets.at(-1).text, /No new order/);
  });
});
test("completed and active prefixes stay fixed for requests and complete orders", () => {
  const f = {...state, status:"running", done:["can"]};
  assert.equal(page.parseOrder("下一件罐头",f),null);
  assert.equal(page.parseOrder("milk last",f),null);
  assert.equal(page.parseOrder("cereal, milk, bread, can",f),null);
  assert.deepEqual(Array.from(page.parseOrder("cereal next",f)),["can","milk","cereal","bread"]);
  assert.deepEqual(Array.from(page.parseOrder("can → milk → cereal → bread",f)),["can","milk","cereal","bread"]);
});
