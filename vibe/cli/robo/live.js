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
  hover: "悬停",
  idle: "待命",
  ready: "已就绪",
  preview: "预览",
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
  if (action === "stop" || action === "reset") cancelAstra(false);
  const payload = { ...details, action, revision };
  if (library) payload.task = library.current;
  if (payload.text) payload.text = payload.text.slice(0, 400);
  ws.send(JSON.stringify(payload));
}
function dispatch(cmd, text, source, partial = false, continuous = false) {
  setDraft(partial ? cmd : null);
  if (partial) return;
  if (cmd?.action === "quiet") return voice.silence();
  if (cmd?.action === "stop") {
    send("stop", { source, text });
    return;
  }
  const answer = statusAnswer(text);
  if (answer) {
    if (source === "text" || cmd || $("model").value === "astra") send("note", { source, text });
    send("note", { source: "system", text: answer });
    voice?.speak(answer);
    return true;
  }
  if (cmd?.action === "resume" && (continuous || latest.manual || $("model").value === "astra")) {
    say(tr("Confirm with Run", "请点击执行确认"));
    return true;
  }
  if ($("model").value === "astra" && ["text", "voice", "realtime"].includes(source)) {
    askAstra(text, source);
    return true;
  }
  if (latest.goal === "sort" && cmd?.action !== "verify") {
    const order = parseOrder(text, latest);
    if (order) send("propose", { ...sortContext(latest), order, source, text });
    else
      say(
        tr(
          "Name the next package or select it below the camera.",
          "请说出下一件物品，或点击画面下方的物品。",
        ),
      );
    return !!order;
  }
  if (!cmd) {
    if (source === "text") {
      send("note", { source, text });
      if ($("model").value === "realtime") {
        if (!voice.ask(text)) say(tr("Connect Realtime first.", "请先连接 Realtime。"));
        return;
      }
    }
    if (source !== "realtime")
      send("note", {
        source: "system",
        text: tr("Try “preview stack”, “run” or “stop”.", "可以说「预览堆叠」「执行」或「停」。"),
      });
    return;
  }
  if (
    (continuous || $("planOnly").checked) &&
    ["stack", "place", "hover", "resume"].includes(cmd.action)
  ) {
    cmd = {
      action: "preview",
      goal: cmd.action === "resume" ? latest.goal : cmd.action,
      target: cmd.target,
    };
  }
  send(cmd.action, { ...cmd, text, source });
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
    report.criterion === "stack_objects"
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
function panel(f) {
  $("state").textContent = label(f.status);
  $("state").className = ["unconfirmed", "failed"].includes(f.status) ? "bad" : "";
  $("phase").textContent = label(f.phase);
  $("cycle").textContent = "F" + f.frame + "  /  " + tr("cycle ", "周期 ") + f.cycle;
  $("targets").textContent = ["red", "green"]
    .map((c) => (f.overlay[c] ? "● " : "○ ") + targetName(c))
    .join("    ");
  $("plan").textContent =
    f.goal === "stack"
      ? tr("Stack red on green", "红块叠到绿块上")
      : f.goal === "place"
        ? tr("Move red to the marker", "把红块放到标记处")
        : f.selected === "red"
          ? tr("Hover over red", "悬停在红块上方")
          : tr("Hover over green", "悬停在绿块上方");
  const busy = f.status === "running";
  $("hint").textContent = recording
    ? tr("Offline replay · no control connection", "离线回放 · 无控制连接")
    : f.status === "unconfirmed"
      ? tr("Stop unconfirmed. Close this session.", "停止未确认，请关闭会话。")
      : busy
        ? tr("Press Esc or click the frame to interrupt.", "按 Esc 或点击画面接管。")
        : f.locked
          ? tr("Reset the scene before the next run.", "请重置场景再执行下一次抓取。")
          : tr(
              "Click a block to preview a hover. Click a clear spot inside the dashed line to place red.",
              "点方块预览悬停，点虚线内的空位预览放置红块。",
            );
  if (view !== "rgb" && !busy && !recording && !f.locked)
    $("hint").textContent = tr(
      "Click a number to preview · Drag to orbit · Pick a free spot in Top",
      "点击编号预览悬停 · 拖动旋转 · 在俯视图点选空位放置红块",
    );
  $("track").replaceChildren(
    ...(f.goal === "hover" ? ["hover"] : phases).map((phase, n) => {
      const i = document.createElement("i");
      if (f.status === "passed" || (busy && n < f.step)) i.className = "done";
      else if (busy && phase === f.phase) i.className = "moving";
      i.title = label(phase);
      return i;
    }),
  );
  $("go").textContent = f.status === "stopped" ? tr("Resume", "继续") : tr("Run", "执行");
  $("go").disabled = busy || f.locked || offline;
  $("verify").disabled = busy || offline;
  $("preview").disabled = f.locked || offline;
  proof(f.checks);
  sortingPanel(f);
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
    say(e.text);
  }
  if (e.kind === "input" || e.kind === "note") say(e.source === "playback" ? "" : label(e.text));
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
    confirmAstraStop();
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
  $("words").placeholder = tr("Try “hover over block 2”", "试试「悬停在 2 号上方」");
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
    if (astraRequest || astraAfterStop) cancelAstra(false);
    const cmd = intent($("words").value, false);
    setDraft(cmd?.action === "preview" ? cmd : null);
  };
  ws.onmessage = (e) => {
    receive(JSON.parse(e.data));
    $("stop").disabled = !latest;
  };
  ws.onclose = (e) => {
    offline = true;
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
    if (latest.goal === "sort") return send("preview");
    send("preview", { goal: "stack" });
    switchView("detail");
  };
  $("go").onclick = () => {
    voice.confirmRun();
    setDraft(null);
    send("resume");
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
    if (!text) return;
    $("words").value = "";
    override();
    dispatch(intent(text, true), text, "text");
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
  seek(+scrub.min);
}
initWorkspace();
language();
if (recording) replay(JSON.parse(recording.textContent));
else live();
