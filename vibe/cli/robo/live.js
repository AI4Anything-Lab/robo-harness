const $ = (id) => document.getElementById(id);
const recording = $("recording");
const canvas = $("camera");
const ctx = canvas.getContext("2d");
const phases = [
  "open",
  "approach",
  "descend",
  "grasp",
  "lift",
  "transfer",
  "lower",
  "release",
  "retreat",
];
const zhLabels = {
  open: "张开夹爪",
  approach: "接近",
  descend: "下降",
  grasp: "抓取",
  lift: "抬起",
  transfer: "转移",
  lower: "放下",
  release: "松开",
  retreat: "撤离",
  withdraw: "竖直撤离并重新观测",
  reobserve: "重新观测",
  hover: "悬停",
  idle: "待命",
  ready: "已就绪",
  preview: "预览",
  cancelled: "已撤销",
  running: "执行中",
  stopping: "停止中",
  stopped: "已停止",
  failed: "未通过",
  passed: "通过",
  unconfirmed: "未确认",
  input: "输入",
  result: "结果",
  command: "动作",
  receipt: "回执",
  connected: "连接",
  rejected: "拒绝",
  verified: "验收",
  fault: "异常",
  stack: "堆叠",
  resume: "继续",
  place: "放置",
  select: "点选",
  table: "标出放置位置",
  reset: "重置",
  verify: "检查",
  stop: "停止",
  note: "记录",
  playback: "播报",
  voice: "语音",
  pointer: "指向",
  text: "文字",
  button: "操作",
  completed: "已完成",
  propose: "提出顺序",
  approve: "确认顺序",
  review: "等待改序",
  cancel_review: "结束等待",
  review_paused: "已暂停",
  discard: "撤销改序",
  settled: "验收通过",
  expired: "已过期",
  queued: "已排队",
  proposed: "待确认",
  applied: "已切换",
  measured: "重新测量",
  model: "模型",
  sort: "分拣",
  audit: "独立验收",
};
let zh = navigator.language.startsWith("zh");
const tr = (en, cn) => (zh ? cn : en);
const label = (word) => (zh && Object.hasOwn(zhLabels, word) ? zhLabels[word] : word);
let ws,
  voice,
  latest,
  shown,
  photo,
  tentative,
  zoom = true,
  revision = 0,
  offline = false,
  imageId = 0;
const say = (text) => {
  $("said").textContent = text;
};
function send(action, details = {}) {
  if (!ws || ws.readyState !== WebSocket.OPEN || !latest) return;
  if (pending && action !== "stop") return;
  if (action === "cancel_preview" || (action === "stop" && details.correction)) {
    $("go").disabled = true;
    cancelAstra(false);
    resetAstraConversation();
  } else if (action === "stop" || action === "reset") cancelAstra(false);
  const payload = { ...details, action, revision };
  if (library) payload.task = library.current;
  if (payload.text) payload.text = payload.text.slice(0, 400);
  ws.send(JSON.stringify(payload));
}
function dispatch(cmd, text, source, partial = false, continuous = false) {
  setDraft(partial ? cmd : null);
  if (partial) return;
  if (cmd?.action === "quiet") return voice.silence();
  const moving = ["running", "stopping", "unconfirmed"].includes(latest.status);
  const stackScene = latest.goal !== "sort";
  if (cmd?.previewOnly || cmd?.action === "cancel_preview") {
    if (moving || !stackScene)
      return send("stop", { source, text, correction: stackScene });
    if (cmd.action === "cancel_preview") {
      send("cancel_preview", { source, text, frame: latest.frame });
      return true;
    }
    if (!cmd.goal && !cmd.target && $("model").value !== "astra") {
      say(tr("Specify the preview target.", "请指定要预览的目标。"));
      return true;
    }
    cmd = { ...cmd };
    delete cmd.previewOnly;
  }
  if (cmd?.action === "stop") {
    if (cmd.conditional && !["running", "stopping", "unconfirmed"].includes(latest.status) &&
        $("model").value === "astra" && latest.goal !== "sort")
      return askAstra(text, source);
    const correction = !!cmd.correction && stackScene;
    send("stop", { source, text, correction });
    if (correction && !cmd.withdraw && $("model").value === "astra")
      return askAstra(text, source, true);
    return;
  }
  if (cmd?.action === "keep_plan") {
    const reply = latest.status === "preview"
      ? tr("Preview kept. Waiting for confirmation.", "预览已保留，等待确认。")
      : latest.status === "running"
        ? tr("The current task is still running.", "当前任务继续执行。")
        : tr("No change to the current state.", "当前状态保持不变。");
    send("note", {source, text});
    send("note", {source:"system", text:reply});
    return true;
  }
  if (cmd?.action === "inspect") {
    if (stackScene && $("model").value === "astra")
      return askAstra(text, source, false, true);
    cmd = null;
  }
  // Stop first, then let the planner interpret the full correction on a new frame.
  const words = text.normalize("NFKC").trim().replace(/\s+/g, " ");
  // A change of mind and the replacement can arrive in different clauses.
  // Only the interruption is local. The planner receives the original utterance.
  const clauses = words.split(/[,。.!;:、\n]+/).map(part => part.trim()).filter(Boolean);
  const change = /^(?:(?:我|我们|想|要|决定|请|先|现在|帮我|麻烦你?|把|将|目标|动作|计划|这个|当前的?)\s*)*(?:改|换|更正|纠正)|^(?:please )?(?:switch|change|correct|revise)\b|\binstead\b/i;
  const taskContent = /拿|抓|夹|拾|放|叠|移|选|取|目标|红|绿|号|\b(?:pick|grasp|lift|take|place|put|stack|move|target|goal|red|green|block|cube)\b/i;
  const question = /[?？]|吗|是否|能否|为什么|怎么|如何|进度|到哪|怎么样|了吗|\b(?:what|why|how|can|could|did|are|is|status|progress)\b/i;
  if (stackScene && moving && (!cmd || cmd.action === "preview") &&
      clauses.some(part => change.test(part)) && taskContent.test(words) && !question.test(words)) {
    send("stop", { source, text, correction: true });
    if ($("model").value === "astra") return askAstra(text, source, true);
    return true;
  }
  const answer = statusAnswer(text);
  if (answer) {
    if (source === "text" || cmd || $("model").value === "astra") send("note", { source, text });
    send("note", { source: "system", text: answer });
    voice?.speak(answer);
    return true;
  }
  if (latest.goal === "sort" && cmd?.action !== "verify") {
    const recovery = sortRecoveryHint(latest);
    if (recovery) {
      showWorkspace(true);
      send("note", {source, text});
      send("note", {source:"system", text:recovery});
      return true;
    }
  }
  // Unknown directives must not leave the old grasp running during inference.
  // Preserve telemetry and observation turns. A new command requires a fresh
  // post-stop frame and an explicit confirmation even if the model is slow.
  if (stackScene && moving && !cmd && words && $("model").value === "astra" &&
      !question.test(words) &&
      !/^(?:where|when|which|who|tell me|describe|report|show me)\b|多少|几号|哪里|哪个|哪块|验收标准|状态|汇报/i.test(words)) {
    // Unknown intent is not a withdrawal. Keep the interrupted target and
    // restrict the post-stop response to an answer or clarification.
    send("stop", {source, text, correction:false});
    return askAstra(text, source, true, true);
  }

  // An unresolved change of mind must not leave the previous target executable.
  // Answer telemetry first, and leave model conversations to their own planner.
  const proposal = latest.status === "preview" || !!latest.interrupted_phase;
  const alternatives = /还是|或者|\bor\b/i.test(text);
  const unclearChange = !cmd && proposal && (alternatives || !$("model").value) &&
    (/还是|或者|\bor\b/i.test(text) || !/[?？]|吗|^(?:how|why|what|where|when|can|could|is|are)\b/i.test(text));
  if (unclearChange && latest.status === "preview" && stackScene &&
      !/拿|抓|放|换|改|叠|执行|不对|错|\b(?:pick|grasp|place|put|switch|change|run|wrong|no)\b/i.test(text)) {
    // Keep the target for reference, but require a new preview before Run.
    canConfirm.blocked = {task:library?.current, plan:latest.plan_id};
    $("go").disabled = true;
    cancelAstra(false);
    send("note", {source, text});
    send("note", {source:"system", text:tr("Specify a new preview to enable Run.",
      "原目标仍可查看，请明确目标并重新预览后再执行。")});
    return true;
  }
  // Asking for clarification does not itself revoke a confirmed target.
  if (cmd?.action === "clarify" && !cmd.rejectMotion && stackScene) {
    send("note", {source, text});
    send("note", {source:"system", text:tr("Please clarify. No new action was started.",
      "请再说明一下，没有启动新动作。")});
    return true;
  }
  if ((cmd?.action === "clarify" || unclearChange) && latest.goal !== "sort") {
    if (["running", "stopping", "unconfirmed"].includes(latest.status))
      return send("stop", { source, text, correction: true });
    // Leave compound instructions to the model, which can only propose a preview.
    if ($("model").value === "astra" &&
        /如果|否则|若|然后|只拿|互换|交换|换位|改成|改为|\b(?:if|instead|then|swap|exchange)\b/i.test(text))
      return askAstra(text, source);
    if (proposal)
      send("cancel_preview", { source, text, frame: latest.frame });
    else send("note", { source, text });
    const reason = proposal
      ? tr("Please specify a new action and target.", "请重新指定要做的动作和对象。")
      : tr("No motion requested. Specify one action and its target to make a plan.",
          "没有新增动作。需要规划时，请明确要做的动作和对象。");
    send("note", {source: "system", text: reason});
    voice?.speak(reason);
    return true;
  }
  if (cmd?.action === "resume") {
    if ($("model").value === "astra" && latest.interrupted_phase && latest.requested_goal)
      return askAstra(text, source);
    const manual = continuous || latest.manual || $("planOnly").checked || $("model").value === "astra";
    const available = canConfirm(latest);
    if (!available || manual) {
      const reply = available
        ? latest.status === "stopped"
          ? tr("Click Resume to reobserve and continue.", "请点击「继续」，重新观察后恢复执行。")
          : tr("Click Run to confirm the current preview.", "请点击「执行」确认当前计划。")
        : tr("No plan to run. Request a new preview.", "没有待执行计划，请先指定动作并预览。");
      if (available) showWorkspace(true);
      send("note", {source, text});
      send("note", {source:"system", text:reply});
      if (source !== "text") voice?.speak(reply);
      return true;
    }
    return send("resume", {source, text, plan_id:latest.plan_id});
  }
  if ($("model").value === "astra" && ["text", "voice", "realtime"].includes(source)) {
    return askAstra(text, source);
  }
  if (latest.goal === "sort" && cmd?.action !== "verify") {
    const order = parseOrder(text, latest);
    if (order) send("propose", { ...sortContext(latest), order, source, text });
    else {
      if (source === "text") send("note", { source, text });
      send("note", {
        source: "system",
        text: tr(
          "No new order was proposed. Use a single affirmative instruction such as “milk next” or “cereal last”, or select an item in the workspace. Negations, conditions and ambiguous changes need clarification.",
          "没有生成新的顺序建议。请用单条肯定指令，如「下一件牛奶」「麦片最后」，或在执行画面中选择物品。否定、条件或含糊的修改需要重新说明。",
        ),
      });
    }
    return source === "text" || !!order;
  }
  if (!cmd) {
    if (source === "text") {
      if ($("model").value === "realtime") {
        if (!voice.ask(text)) {
          say(tr("Connect Realtime first.", "请先连接 Realtime。"));
          return false;
        }
        send("note", { source, text });
        return true;
      }
      send("note", { source, text });
    }
    if (source !== "realtime")
      send("note", {
        source: "system",
        text: tr(
          (moving ? "The current task is still running. " : "No new action was started. ") +
          "The local assistant did not recognize this command. For a pickup, try “preview picking up red”; for stacking, “preview stack”. Then press Run. Configure a model in Settings for more complex requests.",
          (moving ? "当前任务仍在执行。" : "没有启动新动作。") +
          "本地助手未识别这句话。抓取请说「预览拿起红块」，堆叠请说「预览堆叠」，再点击「执行」。更复杂的表达请在设置中配置模型。",
        ),
      });
    return;
  }
  if (
    (continuous || latest.status === "cancelled" || (latest.goal === "none" && latest.manual) ||
      $("planOnly").checked) &&
    ["stack", "pick", "place_on", "place", "hover"].includes(cmd.action)
  ) {
    cmd = {
      action: "preview",
      goal: cmd.action,
      target: cmd.target,
      object: cmd.object,
      support: cmd.support,
    };
  }
  if (cmd.action === "preview" && (continuous || $("planOnly").checked))
    cmd = { ...cmd, manual_confirmation: true };
  send(cmd.action, { ...cmd, text, source });
}
function canConfirm(frame) {
  const blocked = canConfirm.blocked;
  if (blocked && blocked.plan === frame?.plan_id && blocked.task === library?.current) return false;
  if (!frame || frame.locked) return false;
  if (frame.goal === "sort") return frame.status === "preview" ||
    (frame.status === "stopped" && !frame.proposal && !frame.review_id);
  if (frame.can_resume != null) return frame.can_resume;
  return !!(frame.requested_goal && frame.plan_id &&
    (frame.status === "preview" || (frame.status === "stopped" && frame.interrupted_phase)));
}
function transform() {
  if (shown?.goal === "sort") return { scale: 1100, left: 10, top: -80 };
  const scale = zoom ? 1792 : 1000;
  return { scale, left: zoom ? -230 : 60, top: zoom ? -560 : 0 };
}
function draw() {
  if (!shown || !photo) return;
  const { scale, left, top } = transform();
  ctx.clearRect(0, 0, 1120, 1000);
  ctx.drawImage(photo, left, top, scale, scale);
  const xy = (p) => [p[0] * scale + left, p[1] * scale + top];
  function path(points, color, closed) {
    ctx.beginPath();
    points.filter(Boolean).forEach((p) => ctx.lineTo(...xy(p)));
    if (closed) ctx.closePath();
    ctx.setLineDash(closed ? [10, 9] : [16, 8]);
    ctx.strokeStyle = "#052e29aa";
    ctx.lineWidth = closed ? 3 : 9;
    if (!closed) ctx.stroke();
    ctx.strokeStyle = color;
    ctx.lineWidth = closed ? 3 : 5;
    ctx.stroke();
    ctx.setLineDash([]);
  }
  const o = shown.overlay;
  path(o.table, "#123039b5", true);
  const target = tentative?.goal === "stack" ? "red" : tentative?.target || shown.selected;
  const route = tentative
    ? [o.hand, o[target], tentative.goal === "stack" ? o.green : null]
    : shown.path;
  path(route, "#85ffda", false);
  function ring(p, radius, color, name) {
    if (!p) return;
    const [x, y] = xy(p);
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.strokeStyle = "#193738aa";
    ctx.lineWidth = 7;
    ctx.stroke();
    ctx.strokeStyle = color;
    ctx.lineWidth = 4;
    ctx.stroke();
    if (!name) return;
    ctx.font = "bold 21px system-ui";
    const w = ctx.measureText(name).width + 22;
    ctx.fillStyle = "#101619ed";
    ctx.fillRect(x - w / 2, y + radius + 6, w, 35);
    ctx.fillStyle = color;
    ctx.textAlign = "center";
    ctx.fillText(name, x, y + radius + 31);
  }
  for (const c of ["red", "green"]) {
    const color = target === c ? "#91efd0" : "#ffffff";
    ring(o[c], scale * (target === c ? 0.036 : 0.03), color, targetName(c));
  }
  if (o.bins) {
    for (const [item, pt] of Object.entries(o.bins)) {
      const active = item === shown.item;
      ring(
        pt,
        active ? 25 : 13,
        active ? "#ffe598" : shown.done.includes(item) ? "#85ffda" : "#ddd",
        active ? itemName(item) : null,
      );
    }
    ring(o.pick, 36, "#85ffda", itemName(shown.item));
  }
  ring(shown.point, 17, "#ffe598", tr("HERE", "这里"));
  ring(o.hand, 10, "#fff");
}
function display(frame) {
  latest = frame;
  if (frame.poses && scene) {
    // A reset can deliver new poses before the next paint. Do not offer a
    // previous frame's buttons during that gap. Running pins remain stop targets.
    if (frame.status !== "running") $("pinRed").hidden = $("pinGreen").hidden = true;
    scene.update(frame);
  }
  $("seed").textContent = "Seed " + frame.seed;
  $("xyz").textContent = frame.hand
    ? "XYZ  " + frame.hand.map((v) => Math.round(v * 1000)).join("  ") + " mm"
    : "";
  const image = new Image(),
    id = ++imageId;
  image.onload = () => {
    if (id !== imageId) return;
    photo = image;
    shown = frame;
    $("loading").hidden = true;
    draw();
  };
  image.src = "data:image/jpeg;base64," + frame.image;
  voice?.observe(frame);
  panel(frame);
}
function proof(report) {
  const p = $("proof");
  p.className = "";
  if (!report?.status) {
    p.textContent = tr("Waiting for verification", "等待验收");
    return;
  }
  if (report.criterion === "sort_objects") {
    const count = report.checks.filter(
      (c) => c.name.endsWith("_settled") && c.status === "passed",
    ).length;
    p.className = report.status === "passed" ? "good" : "bad";
    p.textContent =
      tr("Bins ", "分区 ") +
      count +
      "/4 · " +
      tr("Order ", "顺序 ") +
      label(report.checks.find((c) => c.name === "placement_order").status);
    return;
  }
  const stable = report.checks?.find((c) => c.name === "stable_stack");
  const error = report.xy_error_m ?? report.error_m;
  p.className = report.status === "passed" ? "good" : "bad";
  const desc =
    report.criterion === "reobserved_target" ? tr("Target reobserved","已重新测量目标")
    : report.criterion === "visually_held" ? tr("Grasp and hold","抓取并保持")
    : report.criterion === "observed_table_arrangement" ? tr("Table positions","台面位置互换")
    : report.criterion === "execution" ? tr("Motion","执行")
    : report.criterion === "stack_objects"
      ? tr("Stack", "堆叠")
      : report.criterion === "hover"
        ? tr("Hover", "悬停")
        : tr("Place", "放置");
  p.textContent =
    desc +
    " · " +
    label(report.status) +
    (stable
      ? " · " + stable.observed + tr(" stable cycles", " 个稳定周期")
      : error != null
        ? " · " + (error * 1000).toFixed(1) + " mm"
        : "");
}
function motionHint(f) {
  if (recording) return tr("Offline replay · no control connection", "离线回放 · 无控制连接");
  if (f.status === "unconfirmed")
    return tr("Stop unconfirmed. Close this session.", "停止未确认，请关闭会话。");
  if (f.locked)
    return f.problem || tr("Reset the scene before the next run.", "请重置场景再执行下一次抓取。");
  if (f.status === "running")
    return tr("Press Esc or click the frame to interrupt.", "按 Esc 或点击画面接管。");
  if (f.alternate_approach && f.status === "failed")
    return tr("Approach stalled. Inspect the scene and preview a 90° wrist turn before resuming.",
      "接近时卡滞，已停机。检查现场后，点「预览恢复」查看旋转 90° 的抓取路线。");
  if (f.problem) return f.problem;
  if (f.status === "cancelled" || (f.status === "stopped" && f.goal === "none" && f.manual))
    return tr("Plan cancelled. Specify a new action and target for preview.",
      "旧计划已撤销。请重新指定动作和对象，预览后再确认执行。");
  if (f.alternate_approach && f.status === "preview")
    return tr("Check the 90° wrist turn. Press Run to resume the exchange.",
      "请检查旋转 90° 后的抓取路径。点击「执行」继续互换。");
  if (f.recovery)
    return tr("Grasp interrupted. Confirm a vertical lift before transfer.", "抓取已中断。确认后先竖直试提，验收通过再转运。");
  if (f.goal === "reobserve" && f.status === "preview")
    return tr("Confirm a vertical retreat to measure the hidden block again.", "确认后先竖直撤离，再重新测量被遮挡的方块。");
  if (f.interrupted_phase && f.status === "stopped")
    return tr("Stopped during ", "中断于") + label(f.interrupted_phase);
  if (f.held && f.goal === "pick")
    return tr("Holding " + targetName(f.held) + ". Give the next placement instruction.",
      "已夹持" + targetName(f.held) + "。请继续指定放置目标。");
  if (f.requested_goal === "swap" && f.status === "preview")
    return tr("Check both destinations. Press Run to confirm the plan.", "请核对两个目标位置，点击「执行」确认计划。");
  if (f.stage < f.stages && f.status === "preview")
    return tr("Move the blocker aside and measure again before picking.", "先移开遮挡物，重新测量后再规划抓取。");
  const color = f.held || (f.goal === "place" ? f.object : null);
  const block = color ? targetName(color) : tr("a block", "方块");
  if (view !== "rgb")
    return tr("Click a number to preview · Drag to orbit · Pick a free spot in Top to place ",
      "点击编号预览悬停 · 拖动旋转 · 在俯视图点选空位放置") + block;
  return tr("Click a block to preview a hover. Click a clear spot inside the dashed line to place ",
    "点方块预览悬停，点虚线内的空位预览放置") + block + tr(".", "。");
}
function panel(f) {
  $("state").textContent = label(f.status);
  $("state").className = ["unconfirmed", "failed"].includes(f.status) ? "bad" : "";
  $("phase").textContent = label(f.phase);
  $("cycle").textContent = "F" + f.frame + "  /  " + tr("cycle ", "周期 ") + f.cycle;
  $("targets").textContent = ["red", "green"]
    .map((c) => (f.overlay[c] ? "● " : "○ ") + targetName(c))
    .join("    ");
  if (f.goal === "none") $("plan").textContent = tr("No pending plan", "无待执行计划");
  else if (f.goal === "stack") $("plan").textContent = tr("Stack red on green", "红块叠到绿块上");
  else if (f.goal === "place")
    $("plan").textContent = tr(
      "Move " + targetName(f.selected) + " to the marker",
      "把" + targetName(f.selected) + "放到标记处",
    );
  else if (f.goal === "pick")
    $("plan").textContent = tr(
      "Pick up " + targetName(f.selected) + " and hold",
      "拿起并保持" + targetName(f.selected),
    );
  else if (f.goal === "place_on")
    $("plan").textContent = tr(
      "Place " + targetName(f.object || f.selected) + " on " + targetName(f.support),
      "把" + targetName(f.object || f.selected) + "放到" + targetName(f.support) + "上",
    );
  else $("plan").textContent = tr(
    "Hover over " + f.selected,
    "悬停在" + (f.selected === "red" ? "红" : "绿") + "块上方",
  );
  if (f.requested_goal==="swap")
    $("plan").textContent = tr("Swap table positions","互换台面位置")+" · "+f.stage+"/"+f.stages+" · "+targetName(f.object);
  if (f.goal === "reobserve")
    $("plan").textContent = tr("Withdraw and reobserve ", "竖直撤离后重新测量") + targetName(f.object);
  if (f.goal_count > 1)
    $("plan").textContent = tr("Goal ", "目标 ") + f.goal_index + "/" + f.goal_count + " · " + $("plan").textContent;
  const busy = f.status === "running";
  $("hint").textContent = motionHint(f);
  $("track").replaceChildren(
    ...(f.goal === "none" ? [] : f.phases?.length ? f.phases : f.goal === "hover" ? ["hover"] : phases).map((phase, n) => {
      const i = document.createElement("i");
      if (f.status === "passed" || (busy && n < f.step)) i.className = "done";
      else if (busy && phase === f.phase) i.className = "moving";
      i.title = label(phase);
      return i;
    }),
  );
  $("go").textContent = f.status === "stopped" && canConfirm(f) ? tr("Resume", "继续") : tr("Run", "执行");
  $("go").disabled = busy || offline || !canConfirm(f) || f.status === "rejected" || (f.held && f.goal === "pick");
  $("verify").disabled = busy || offline || f.goal === "none";
  $("preview").disabled = f.locked || offline;
  proof(f.checks);
  sortingPanel(f);
  if (f.alternate_approach)
    $("preview").querySelector("span").textContent = tr("Preview recovery", "预览恢复");
  syncComposer();
}
function log(e) {
  const div = document.createElement("div");
  const t = document.createElement("time"),
    b = document.createElement("b"),
    msg = document.createElement("span");
  t.textContent = e.time.toFixed(2);
  b.textContent = label(e.source || e.kind);
  msg.textContent =
    (e.plan_id
      ? "P" + e.plan_id + " · " + e.phase_id + " · F" + (e.request_frame ?? e.frame) + "  "
      : "") + label(e.text);
  if (["fault", "unconfirmed", "rejected"].includes(e.kind)) {
    msg.className = "bad";
    say("");
  }
  if (e.kind === "input") say("");
  div.append(t, b, msg);
  $("feed").prepend(div);
  if ($("feed").childElementCount > 60) $("feed").lastChild.remove();
}
function receive(e) {
  if (e.kind === "library") {
    indexTasks(e);
    return;
  }
  if (e.kind === "scene") {
    loadScene(e.geometry);
    return;
  }
  if (pending && e.kind === "rejected") {
    pending = keepDraft = false;
    syncComposer();
  }
  // Open once for a new plan. A later phase must respect a manually closed panel.
  if (
    !recording &&
    (["preview", "proposed", "review_paused", "unconfirmed"].includes(e.kind) ||
      (e.kind === "command" && !runCard && latest?.status !== "running") ||
      (e.kind === "frame" && e.status === "running" && latest?.status !== "running"))
  )
    showWorkspace(true);
  revision = e.revision;
  recordEvidence(e);
  chatEvent(e);
  if (e.kind === "frame") {
    display(e);
    const request = takeAstraAfterStop(e, library?.current ?? "");
    if (request) requestAstra(request);
    return;
  }
  log(e);
  if (e.kind === "verified" || e.kind === "audit") proof(e.checks);
  if (["stopping", "connected", "command"].includes(e.kind)) $("ack").textContent = "";
  if (e.kind === "stopped" && e.acknowledged && astraAfterStop) {
    confirmAstraStop(e);
  }
  if (e.kind === "unconfirmed" && astraAfterStop) {
    astraAfterStop = null;
    say(
      tr(
        "Astra request cancelled because the stop was not confirmed.",
        "停止未获确认，已取消 Astra 请求。",
      ),
    );
  }
  if (e.kind === "stopped" && e.acknowledged && e.text !== "Plan complete") {
    $("ack").textContent = "✓ STOP ACK · " + e.cycle;
    if (e.text === "Operator stop") voice?.speak(tr("Motion halted.", "机械臂已停下。"));
  }
  if (e.kind === "unconfirmed") {
    $("ack").textContent = "NO ACK";
    if (latest) panel({ ...latest, status: "unconfirmed", locked: true });
  }
  if (e.kind === "preview") voice?.speak(tr("The path is highlighted.", "已标出路径。"));
  if (e.kind === "command" && ["open", "hover"].includes(e.phase))
    voice?.speak(tr("The arm is moving. I am listening.", "机械臂开始移动，我在听。"));
  if (e.kind === "result")
    voice?.speak(
      e.status === "passed"
        ? tr("Verification passed.", "验收通过。")
        : tr("Verification failed.", "验收未通过。"),
    );
}
function language() {
  document.documentElement.lang = zh ? "zh-CN" : "en-US";
  document.querySelectorAll("[data-zh]").forEach((node) => {
    node.dataset.en ??= node.textContent;
    node.textContent = tr(node.dataset.en, node.dataset.zh);
  });
  $("lang").textContent = tr("中文", "EN");
  if (!nativeAstra())
    $("modelInfo").textContent = tr(
      "Local commands work offline. Astra is available in the Mac app.",
      "本地指令可离线使用。Astra 可在 Mac App 中使用。",
    );
  $("words").placeholder = tr("Enter a task…", "输入任务…");
  translateControls();
  $("privacy").textContent = tr("Saved locally  ·  Esc to stop", "自动保存在本机  ·  Esc 停止");
  $("assistant").querySelector("span").textContent =
    $("model").selectedOptions[0].textContent.split(" · ")[0];
  renderTasks();
  if (latest) panel(latest);
  draw();
}
$("lang").onclick = () => {
  voice?.close();
  zh = !zh;
  savePrefs();
  language();
};
$("zoom").onclick = () => {
  zoom = !zoom;
  $("zoom").textContent = zoom ? "1.6×" : "1×";
  draw();
};
function live() {
  ws = new WebSocket("ws://" + location.host + location.pathname);
  voice = makeVoice({
    getFrame: () => latest,
    send,
    dispatch,
    say,
    tr,
    element: $,
    onState: listenState,
  });
  $("muteMic").onclick = () => voice.close();
  $("words").oninput = () => {
    syncComposer();
    if (astraRequest || astraAfterStop) cancelAstra(false);
    const cmd = intent($("words").value, false);
    // Typing is never a preview request. Only mark provisional targets in an open view.
    setDraft(!$("workspace").hidden && cmd?.action === "preview" ? cmd : null);
  };
  ws.onmessage = (e) => {
    receive(JSON.parse(e.data));
  };
  ws.onclose = (e) => {
    offline = true;
    syncComposer();
    cancelAstra(false);
    voice.close();
    say(
      e.reason ||
        tr("Session closed. See the terminal for your replay.", "会话已关闭，回放路径见终端。"),
    );
    $("state").textContent = tr("Offline", "已断开");
    $("loading").hidden = true;
    document
      .querySelectorAll("[data-live] button,[data-live] input,#stop")
      .forEach((b) => (b.disabled = true));
  };
  const override = () => {
    voice.interrupt();
    setDraft(null);
  };
  $("stop").onclick = () => {
    override();
    send("stop");
  };
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !e.repeat && (busy() || !document.querySelector("dialog[open]")))
      $("stop").click();
  });
  $("preview").onclick = () => {
    override();
    if (!latest || pending || offline) return;
    if (latest.alternate_approach)
      return send("preview", {goal:"resume", frame:latest.frame, text:tr("Preview recovery","预览恢复")});
    if (latest.goal === "sort")
      return send("preview", { text: tr("Preview the next pick", "预览下一件抓取") });
    send("preview", { goal: "stack", text: tr("Preview a stack", "预览堆叠路径") });
    switchView("detail");
  };
  $("go").onclick = () => {
    voice.confirmRun();
    setDraft(null);
    if (!canConfirm(latest) || $("go").disabled || latest.revision !== revision) return;
    send("resume", { plan_id: latest.plan_id });
  };
  $("reset").onclick = () => {
    override();
    send("reset");
  };
  $("verify").onclick = () => send("verify");
  canvas.onclick = (e) => {
    if (!shown) return;
    override();
    const rect = canvas.getBoundingClientRect(),
      { scale, left, top } = transform();
    const x = (((e.clientX - rect.left) * 1120) / rect.width - left) / scale;
    const y = (((e.clientY - rect.top) * 1000) / rect.height - top) / scale;
    if (latest.status === "running") return send("stop", { source: "pointer" });
    if (latest.goal === "sort") return;
    if (Math.min(x, y) >= 0 && Math.max(x, y) <= 1)
      send("select", { source: "pointer", frame: shown.frame, x, y });
  };
  document.querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    const text = $("words").value.trim();
    if (!text || !latest || offline || pending) return;
    override();
    // A configuration prompt can decline the message before it reaches the assistant.
    if (dispatch(intent(text, true), text, "text") !== false) $("words").value = "";
    syncComposer();
  };
  window.addEventListener("pagehide", () => {
    voice.close();
    ws.close();
  });
}
function replay(events) {
  document.querySelectorAll("[data-live]").forEach((b) => (b.hidden = true));
  canvas.style.cursor = "default";
  $("mode").textContent = tr("Replay", "回放");
  $("title").textContent = tr("Task replay", "任务回放");
  $("review").hidden = false;
  const scrub = $("scrub"),
    play = $("play");
  const end = events.at(-1)?.time || 0;
  scrub.max = end;
  let index = 0,
    timer = 0,
    previous = -1;
  function seek(time) {
    if (time < previous) {
      index = 0;
      shown = latest = photo = tentative = null;
      imageId++;
      resetChat();
      $("ack").textContent = "";
      say("");
    }
    previous = time;
    let frame;
    while (index < events.length && events[index].time <= time) {
      const e = events[index++];
      if (e.kind === "frame") {
        frame = e;
        recordEvidence(e);
      } else receive(e);
    }
    if (frame) display(frame);
    scrub.value = time;
    $("clock").textContent = time.toFixed(1) + " / " + end.toFixed(1) + " s";
  }
  function pause() {
    cancelAnimationFrame(timer);
    timer = 0;
    play.textContent = "▶";
  }
  play.onclick = () => {
    if (timer) return pause();
    const start =
      performance.now() - 1000 * (+scrub.value >= end - 0.01 ? +scrub.min : +scrub.value);
    play.textContent = "Ⅱ";
    function step(now) {
      const t = Math.max(+scrub.min, Math.min(end, (now - start) / 1000));
      seek(t);
      if (t >= end) pause();
      else timer = requestAnimationFrame(step);
    }
    timer = requestAnimationFrame(step);
  };
  jumpTo = (time) => {
    pause();
    seek(time);
  };
  scrub.oninput = () => {
    pause();
    seek(+scrub.value);
  };
  scrub.min = events.find((e) => e.kind === "frame")?.time || 0;
  // A library entry opens on its outcome. A standalone replay starts at the first frame.
  seek(recording.hasAttribute("data-history") ? end : +scrub.min);
}
initWorkspace();
language();
if (recording) replay(JSON.parse(recording.textContent));
else live();
