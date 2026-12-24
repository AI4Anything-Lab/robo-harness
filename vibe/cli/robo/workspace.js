let library = null,
  scene = null,
  view = "wide",
  pending = false,
  editing = false,
  picked = null;
const icons = {
  panel: "M3 4h18v16H3ZM15 4v16",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.5M3 12h.5M3 18h.5",
  wave: "M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4",
  new: "M12 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-7M10 14l-1 3 3-1 10-10-2-2Z",
  search: "M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0M16 16l6 6",
  split: "M3 4h18v16H3ZM9 4v16",
  box: "M12 2 2 7v10l10 5 10-5V7ZM2 7l10 5 10-5M12 12v10",
  settings:
    "M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  star: "m12 2 3.1 6.5 7 1-5 5 1.2 7L12 18l-6.3 3.5 1.2-7-5-5 7-1Z",
  activity: "M2 12h5l3-9 4 18 3-9h5",
  stop: "M5 5h14v14H5Z",
  expand: "M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6",
  spark: "M10 3q0 9 9 9-9 0-9 9 0-9-9-9 9 0 9-9ZM19 2v6m-3-3h6",
  path: "M7 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0M7 6h10a3 3 0 1 1 0 6H7a3 3 0 1 0 0 6h13m-3-3 3 3-3 3",
  target: "M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 2v5m0 10v5M2 12h5m10 0h5",
  cursor: "m4 3 6 18 3-7 7-3Z",
  arrow: "M5 19 19 5M7 5h12v12",
  plus: "M12 4v16M4 12h16",
  mic: "M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 11a7 7 0 0 0 14 0M12 18v4",
  down: "m6 9 6 6 6-6",
  send: "M12 20V4m-7 7 7-7 7 7",
  reset: "M4 4v6h6M4 10a8 8 0 1 1 1 7",
  task: "M4 3h16v14H9l-5 4Z",
};
function glyph(name) {
  const i = document.createElement("i");
  i.innerHTML =
    '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    icons[name] +
    '"/></svg>';
  return i;
}
// The simulator stays connected while the conversation owns the full window.
function showWorkspace(open) {
  const visible = !!recording || open;
  document.body.classList.remove("reveal");
  $("workspace").hidden = !visible;
  document.body.classList.toggle("execution", visible);
  $("showStage").setAttribute("aria-expanded", String(visible));
  if (!visible) {
    setLog(false);
    focusWorkspace(false);
  }
  syncActivity();
}
function setLog(open) {
  if (open) showWorkspace(true);
  $("log").hidden = !open;
  $("toggleLog").setAttribute("aria-expanded", String(open));
}
function focusWorkspace(focus) {
  document.body.classList.toggle("focus", focus);
  $("expand").setAttribute("aria-pressed", String(focus));
}
function syncActivity() {
  const moving = !recording && !offline && ["running", "stopping"].includes(latest?.status);
  document.body.classList.toggle("moving", moving);
  const status = $("composerStatus");
  const summary =
    !latest || offline || pending || recording || !$("workspace").hidden
      ? ""
      : moving
        ? tr("In motion", "机械臂执行中") + " · " + label(latest.phase)
        : latest.proposal
          ? tr("Review the sorting order", "请确认分拣顺序")
          : latest.status === "preview"
            ? tr("Ready for review", "计划待确认")
            : latest.status === "stopped"
              ? $("ack").textContent || label("stopped")
              : latest.status === "unconfirmed"
                ? tr("Stop unconfirmed", "尚未确认停止")
                : "";
  status.hidden = !summary;
  const text = status.querySelector("span");
  if (text.textContent !== summary) text.textContent = summary;
}
function syncComposer() {
  const ready = !!latest && !pending && !offline && !recording;
  $("submit").disabled = !ready || !$("words").value.trim();
  $("scene").disabled = !ready || !library || busy();
  $("new").disabled = !ready || busy();
  $("reset").disabled = !ready || busy();
  $("hover").disabled = $("choose").disabled = !ready || latest.locked;
  $("arrange").disabled = !ready || busy();
  $("title").disabled = !library || !ready || busy();
  $("pin").disabled = !library || !ready;
  $("stop").disabled = !ready;
  syncActivity();
  $("mode").classList.toggle("online", ready);
  $("mode").classList.toggle("offline", offline);
  if (!recording) {
    const connection = offline
      ? tr("Disconnected", "已断开")
      : ready
        ? tr("Local simulation", "本地仿真")
        : tr("Preparing simulation…", "仿真准备中…");
    if ($("connection").textContent !== connection) $("connection").textContent = connection;
  }
}
function translateControls() {
  const labels = {
    sidebar: tr("Toggle sidebar", "切换侧边栏"),
    expand: tr("Toggle focus view", "切换画面大小"),
    showStage: tr("Toggle workspace", "显示或收起执行画面"),
    pin: tr("Pin task", "置顶任务"),
    pastPin: tr("Pin task", "置顶任务"),
    toggleLog: tr("Events", "事件记录"),
    closeLog: tr("Close events", "关闭事件记录"),
    audio: tr("Voice settings", "语音设置"),
    shortcuts: tr("Commands", "任务指令"),
    reset: tr("Reset scene", "重置场景"),
    words: tr("Instruction", "给机器人的任务"),
    submit: tr("Send task", "发送任务"),
    scene: tr("Task scene", "任务场景"),
    new: tr("New task", "新任务"),
    settings: tr("Settings", "设置"),
    palette: tr("Search & commands", "搜索与命令"),
  };
  for (const [id, title] of Object.entries(labels)) {
    $(id).title = title;
    $(id).setAttribute("aria-label", title);
  }
  for (const b of document.querySelectorAll("[data-dismiss]"))
    if (b.textContent === "×") b.setAttribute("aria-label", tr("Close", "关闭"));
  $("assistant").title = tr("Assistant settings", "助手设置");
  $("messages").setAttribute("aria-label", tr("Conversation", "任务对话"));
  $("past").title = tr("Task replay", "任务回放");
  $("scrub").setAttribute("aria-label", tr("Replay time", "回放时间"));
  $("play").setAttribute("aria-label", tr("Play or pause", "播放或暂停"));
  $("workspace").setAttribute("aria-label", tr("Workspace", "执行画面"));
  syncComposer();
}
function switchView(name) {
  view = scene ? name : "rgb";
  $("camera").hidden = $("zoom").hidden = view !== "rgb";
  $("three").hidden = $("pins").hidden = view === "rgb";
  document.querySelectorAll("[data-view]").forEach((b) => {
    b.classList.toggle("chosen", b.dataset.view === view);
    b.disabled = !scene && b.dataset.view !== "rgb";
  });
  if (view !== "rgb") scene.reset(view);
  if (latest) panel(latest);
}
function loadScene(geometry) {
  if (!scene) {
    try {
      scene = window.createStudioScene(
        $("three"),
        geometry,
        projectLabels,
        recording ? null : select3D,
      );
    } catch {
      scene = null;
    }
  }
  switchView(scene ? "wide" : "rgb");
}
function message(text, type = "assistant") {
  const item = document.createElement("div");
  item.className = "message " + type;
  if (!["user", "event"].includes(type)) {
    const b = document.createElement("b");
    b.append(glyph("spark"), "Robo");
    item.append(b);
  }
  item.append(document.createTextNode(text));
  const area = $("messages");
  const follow = area.scrollHeight - area.clientHeight - area.scrollTop < 80 || type === "user";
  document.body.classList.add("talking");
  $("chat").append(item);
  if (follow) area.scrollTop = area.scrollHeight;
  return item;
}
function resetChat() {
  resetEvidence();
  setDraft(null);
  document.body.classList.remove("talking");
  $("chat").replaceChildren();
  $("feed").replaceChildren();
  $("ack").textContent = "";
  say("");
}
function eventProblem(e) {
  const hidden = /^Cannot isolate (milk|can|cereal|bread) in RGB-D/.exec(e.text);
  if (!hidden) return e.text;
  const name = itemName(hidden[1]);
  const fallback = latest?.proposal
    ? tr("Discard this order to try another item.", "请撤销这次改序，换一件先抓。")
    : tr("Choose a different item or reset the scene.", "请换一件物品或重置场景。");
  return (
    tr("The camera cannot identify " + name + ". ", "当前画面里无法单独识别" + name + "。") +
    fallback
  );
}
function chatEvent(e) {
  if (e.scene === "PickPlaceAll") {
    sortEvent(e);
    if (e.kind === "preview") {
      message(sortNames(e.order) + tr(" · Press Run to confirm", " · 点击执行开始"));
      return;
    }
  }
  if (e.kind === "input" && e.source !== "model" && e.source !== "system") {
    const names = {
      preview: e.text && e.text !== e.action ? e.text : tr("Preview stack", "预览堆叠路径"),
      resume: tr("Run", "执行"),
      verify: tr("Check current task", "检查当前任务"),
      select: tr("Select target", "点选目标"),
      table: tr("Mark destination", "标出放置位置"),
    };
    message(
      e.source === "button" || e.source === "pointer"
        ? e.scene === "PickPlaceAll"
          ? e.text === e.action
            ? label(e.action)
            : e.text
          : e.source === "pointer" && e.text !== e.action
            ? e.text
            : names[e.action] || label(e.action)
        : e.text,
      "user",
    );
  }
  if (
    e.kind === "note" &&
    ["text", "voice", "realtime"].includes(e.source) &&
    !consumeAstraEcho(e.text)
  )
    message(e.text, "user");
  if (e.kind === "note" && e.source === "system") message(e.text);
  if (e.kind === "note" && e.source === "model" && !consumeAstraEcho(e.text))
    message(e.text, "assistant");
  if (e.kind === "preview" && e.alternate_approach)
    message(tr("The exchange still uses both original locations. Confirm a 90° wrist turn before approaching ",
      "保留交换前的两个位置。确认后将抓取方向旋转 90°，重新接近") + targetName(e.object));
  if (e.kind === "preview" && e.after?.length) {
    const later = e.after.map(item => item.action === "pick"
      ? tr("pick and hold ", "拿起并保持") + targetName(item.object)
      : tr("place ", "把") + targetName(item.object) + tr(" on ", "放到") + targetName(item.support) + tr("", "上"));
    message(tr("Confirm all goals · exchange and verify table positions → ", "确认全部目标 · 互换并验收两个位置 → ") + later.join(" → "));
  } else if (e.kind === "preview" && e.text === "reobserve")
    message(tr("Withdraw vertically with open fingers, remeasure, then replan the confirmed goal.", "确认后先张开夹爪竖直撤离，重新看到目标后再规划抓取。"));
  else if (e.kind==="preview" && e.alternate_approach) return;
  else if (e.kind==="preview" && e.requested_goal==="swap")
    message(tr("I saved both starting points. I’ll move one block aside, swap positions and check both blocks on the table.","已记住两个起点。确认后先腾出空位，逐次换位，再核对两个方块是否都在桌面上的目标位置。"));
  else if(e.kind==="preview" && e.recovery)
    message(tr("I’ll verify a vertical lift before continuing.","确认后先竖直试提，验证夹持后再继续。"));
  else if(e.kind==="preview" && e.text==="pick")
    message(tr("Ready to lift and hold ","确认后将拿起并保持夹持")+targetName(e.object));
  else if(e.kind==="preview" && e.stages>1)
    message(tr("First move the blocker aside and remeasure, then continue.","确认后先移开遮挡物，再重新测量并继续。"));
  else if (e.kind === "preview")
    message(
      e.text === "hover"
        ? tr(
            "I marked the hover point 10 cm above the block. Run when ready.",
            "已标出方块上方 10 厘米的悬停点。确认后点「执行」。",
          )
        : e.text === "place"
          ? tr("I marked the drop point. Run to move ", "已标出放置点。点「执行」把") +
            (e.object || e.held ? targetName(e.object || e.held) : tr("the block", "方块")) +
            tr(" there.", "移到这里。")
          : tr(
              "I planned a grasp, transfer and release. Inspect the dashed line in Close view, then run.",
              "已规划抓取、转移和释放。切到近景查看虚线，确认后点「执行」。",
            ),
    );
  if (e.kind === "revoked")
    message(tr("Previous plan cancelled. Specify a new action and target for preview.",
      "旧计划已撤销。请重新指定动作和对象，预览后再确认执行。"), "event");
  if (e.kind === "cancelled") {
    const line = tr("Plan cancelled. Nothing moved.", "已撤销计划，机械臂保持原样。");
    message(line, "event");
    if (!recording) voice?.speak(line);
  }
  if (e.kind === "stopped" && e.text !== "Plan complete")
    message(tr("Stop confirmed at cycle ", "已确认停止，控制周期 ") + e.cycle, "event");
  if (e.kind === "verified") {
    proof(e.checks);
    const goal = e.goal_count > 1 ? tr("Goal ", "目标 ") + e.goal_index + "/" + e.goal_count + " · " : "";
    message(goal+(e.stages>1 ? tr("Stage ","阶段 ")+e.stage+"/"+e.stages+" · " : "")+$("proof").textContent, e.text === "passed" ? "good" : "bad");
  }
  if (["rejected", "unconfirmed", "fault"].includes(e.kind)) message(eventProblem(e), "bad");
  if (e.kind === "connected" && $("chat").children.length)
    message(tr("Scene reset", "场景已重置"), "event");
}
function statusAnswer(text) {
  if (!latest) return null;
  // Only answer whole, unambiguous telemetry questions here. Preserve the full
  // original utterance for visual reasoning, follow-ups and multi-part requests.
  text = text
    .normalize("NFKC")
    .trim()
    .replace(/[?？!！.。]+$/, "")
    .trim()
    .replace(/\s+/g, " ");
  const help = /^(?:help|how to use|what can you do|帮助|怎么用|(?:你|robo)?能做什么|有什么功能)$/i.test(text);
  const criteria =
    /^(?:验收标准(?:是什么)?|怎么验收|(?:what are the )?(?:verification )?criteria)$/i.test(text);
  const progress =
    /^(?:请问)?(?:你|机械臂|机器人)?(?:现在|目前|当前)?(?:状态|进度|什么情况|到哪(?:儿|里)?了?|(?:正?在)(?:做|干)什么|哪一步了?|怎么样|完成了吗|顺序(?:是什么)?|下一件是什么|任务进度|进度如何|进度怎么样)$/.test(
      text,
    ) ||
    /^(?:(?:what(?:'s| is) (?:the )?)?(?:current )?(?:status|progress|order)|what are you doing(?: now)?)$/i.test(
      text,
    );
  const f = latest;
  if (f.goal === "sort") {
    if (criteria)
      return tr(
        "Each item must stay in its assigned bin for 20 stable cycles after release and retreat, in order.",
        "每件物品都要按顺序放入指定分区，松开并撤离后连续稳定 20 个周期。",
      );
    if (progress)
      return (
        label(f.status) +
        " · " +
        f.done.length +
        "/4 · " +
        sortNames(f.order) +
        " · " +
        label(f.phase) +
        (f.approved ? " · " + sortNames(f.proposal) : "")
      );
    if (help)
      return tr(
        "This scene sorts four items into assigned bins. Preview the next pick, confirm the order and press Run. You can request a new order during execution. A stop while holding an item requires a scene reset.",
        "当前场景可将四件物品放入指定分区。先点「预览下一件抓取」，确认顺序后点「执行」；运行中可调整后续顺序。夹持物品时停机后需要重置场景。",
      );
    return null;
  }
  if (help)
    return tr(
      "I can pick up blocks, stack them, hover above a target and place a block at a selected table position. Try “preview picking up red”, “preview stack” or “preview hover over green”, then press Run. The local assistant uses fixed commands; configure a model in Settings for more complex requests. Press Esc to stop.",
      "可以抓取积木、堆叠、悬停，也可以在俯视图点选桌面位置放置。试试「预览拿起红块」「预览堆叠」「预览悬停在绿块上方」，确认后点「执行」。本地助手使用固定指令，更复杂的表达需要在设置中配置模型。按 Esc 停止。",
    );
  if (
    f.targets &&
    /^(?:(?:红|绿|一号|二号|[12]\s*号)(?:色)?(?:方块|积木|块)?(?:在哪(?:里|儿)?|的位置)|where is (?:the )?(?:red|green|block [12])(?: block)?)$/i.test(
      text,
    )
  ) {
    const color = /红|一号|1\s*号|red|block 1/i.test(text)
      ? "red"
      : /绿|二号|2\s*号|green|block 2/i.test(text)
        ? "green"
        : null;
    if (color) {
      const p = f.targets[color];
      return (
        targetName(color) +
        (p
          ? " · XYZ  " + p.map((v) => Math.round(v * 1000)).join("  ") + " mm · RGB-D F" + f.frame
          : tr(" is out of sight.", "当前被遮挡，无法定位。"))
      );
    }
  }
  if (progress && f.status === "running") {
    const stage = f.stages > 1 ? f.stage + "/" + f.stages + " · " : "";
    return stage + $("plan").textContent + " · " + label(f.phase) + " · F" + f.frame;
  }
  if (progress)
    return [
      $("plan").textContent,
      label(f.status),
      label(f.interrupted_phase || f.phase),
      $("targets").textContent,
      $("xyz").textContent,
      $("proof").textContent,
    ].join(" · ");
  return criteria ? verificationCriteria(f) : null;
}

function verificationCriteria(f) {
  const goal = f.requested_goal || f.goal;
  const checks = f.checks?.criterion === "stack_objects" && goal !== "stack" ? {} : f.checks || {};
  const criterion = checks.criterion || {
    stack: "stack_objects", pick: "visually_held", hover: "hover",
    place_on: "observed_object_on_support", place: "observed_object_on_table",
    swap: "observed_table_arrangement", reobserve: "reobserved_target",
  }[goal];
  const name = (color, fallback) => color ? targetName(color) : fallback;
  const object = name(checks.object || f.requested_object || f.object || f.selected, tr("The block", "目标方块"));
  const support = name(checks.support || f.requested_support || f.support, tr("the support", "支撑方块"));
  switch (criterion) {
    case "stack_objects":
      return tr("Release red on green. Both blocks must stay stable for 20 consecutive cycles.",
        "红块松开后落在绿块上，两块都要连续稳定 20 个控制周期。");
    case "visually_held":
      return object + tr(" must be within 75 mm of the gripper, with its top more than 25 mm above the 840 mm reference height.",
        "距夹爪须小于 75 毫米，顶面须比 840 毫米基准高出超过 25 毫米。");
    case "observed_object_on_support":
      return object + tr(" on ", "放在") + support +
        tr(". Horizontal error must be under 25 mm and the top face must be more than 25 mm and less than 90 mm higher.",
          "上。水平误差须小于 25 毫米，顶面高度差须大于 25 毫米且小于 90 毫米。");
    case "observed_table_arrangement":
      return tr("Both blocks must be on the table, each less than 25 mm from the other’s starting position horizontally.",
        "两个方块都须在桌面上，各自与对方初始位置的水平误差须小于 25 毫米。");
    case "observed_object_on_table":
      return object + tr(" must be on the table with horizontal error under 25 mm from the marked point.",
        "须在桌面上，与标记点的水平误差须小于 25 毫米。");
    case "hover":
      return tr("The gripper must be less than 15 mm from the point 100 mm above ", "夹爪与") + object +
        tr(".", "上方 100 毫米处的目标点相距须小于 15 毫米。");
    case "reobserved_target":
      return object + tr(" must be visible again within 25 mm of its last measurement, without contact.",
        "须重新可见，与上次测量位置相距小于 25 毫米，且夹爪未接触。");
    default:
      return tr("No verification criteria are available for this plan.", "当前没有可用的验收标准。");
  }
}
function studio(data) {
  if (!library || offline || pending || !ws || ws.readyState !== 1) return;
  ws.send(JSON.stringify({ ...data, current: library.current }));
}
function titleFor(t) {
  return (
    t.title ||
    (t.scene === "PickPlaceAll" ? tr("Sort", "四件分拣") : tr("Stack", "堆叠任务")) + " · " + t.seed
  );
}
function busy() {
  return pending || ["running", "stopping", "unconfirmed"].includes(latest?.status);
}
function openTask(t) {
  if (t.id === library.current) {
    document.body.classList.remove("reveal");
    $("words").focus();
    return;
  }
  if (busy()) return say(tr("Stop motion first", "请先停止机械臂"));
  picked = t;
  voice?.close();
  document.body.classList.remove("reveal");
  $("pastTitle").title = $("pastTitle").textContent = titleFor(t);
  $("pastPin").setAttribute("aria-pressed", t.pinned);
  // The sandboxed recording cannot read the main window's preferences.
  const theme = document.documentElement.classList.contains("light") ? "light" : "dark";
  $("past").src =
    location.pathname + "/history/" + t.id + "#" + document.documentElement.lang + "/" + theme;
  $("history").showModal();
}
function renderTasks() {
  if (!library) return;
  const active = library.items.find((t) => t.id === library.current);
  $("title").textContent =
    active.title || (active.started ? titleFor(active) : tr("New task", "新任务"));
  $("title").title = $("title").textContent + " · " + tr("Rename task", "重命名任务");
  $("scene").value = active.scene;
  $("pin").setAttribute("aria-pressed", active.pinned);
  const previous = library.items.filter((t) => t.id !== library.current && t.started !== false);
  const visible =
    active.started || active.title || active.pinned ? [active, ...previous] : previous;
  $("recents").hidden = !visible.length;
  $("tasks").replaceChildren(
    ...visible.map((t) => {
      const b = document.createElement("button");
      const s = document.createElement("span");
      s.textContent = titleFor(t);
      b.title =
        s.textContent + " · " + label(t.status) + " · " + new Date(t.created).toLocaleString();
      b.append(glyph(t.pinned ? "star" : "task"), s);
      b.setAttribute("aria-label", b.title);
      if (t.id === library.current) b.setAttribute("aria-current", "page");
      b.classList.toggle("here", t.id === library.current);
      b.onclick = () => openTask(t);
      return b;
    }),
  );
}
function indexTasks(data) {
  const changed = library?.current !== data.current;
  if (changed) {
    pending = false;
    showWorkspace(false);
    document.body.classList.remove("reveal", "sorting");
    $("sortPanel").hidden = true;
    $("arrange").hidden = true;
    $("pinRed").hidden = $("pinGreen").hidden = true;
    voice?.close();
    cancelAstra(false);
    resetAstraConversation();
    resetChat();
    revision = 0;
    photo = shown = latest = null;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    imageId++;
    switchView("rgb");
    $("loading").hidden = false;
    if (library && !keepDraft) $("words").value = "";
    keepDraft = false;
    $("stop").disabled = true;
  }
  library = data;
  document.querySelectorAll("[data-library]").forEach((n) => (n.hidden = false));
  renderTasks();
  syncComposer();
}
function editTask(rename = false, base = null, preserveDraft = false) {
  if (!library || busy() || !latest)
    return say(
      tr(
        "Wait for the current operation or stop it first.",
        "请先等待当前操作完成，或按 Esc 停止。",
      ),
    );
  editing = rename;
  $("edit").dataset.preserveDraft = String(preserveDraft);
  $("editHeading").textContent = rename
    ? tr("Rename task", "重命名任务")
    : tr("New task", "新建任务");
  $("taskTitle").value = rename ? $("title").textContent : "";
  $("taskTitle").placeholder = tr("Task name (optional)", "任务名称（选填）");
  $("sceneField").hidden = $("layout").hidden = rename;
  $("sceneChoice").value = base?.scene ?? latest.scene ?? "Stack";
  $("sceneChoice").onchange = () => {
    $("number").value = $("sceneChoice").value === "PickPlaceAll" ? 2702 : 1203;
  };
  $("sceneChoice").dataset.order = JSON.stringify(base?.order ?? null);
  $("number").value = base?.seed ?? latest.seed;
  $("edit").showModal();
  $("taskTitle").focus();
  $("taskTitle").select();
}
let keepDraft = false;
function startTask(data, preserve = false) {
  if (!library || busy() || !latest || offline || ws?.readyState !== WebSocket.OPEN) return;
  keepDraft = preserve;
  voice.close();
  cancelAstra(false);
  studio({ studio: "new", target: library.current, ...data });
  pending = true;
  showWorkspace(false);
  document.body.classList.remove("reveal");
  $("loading").hidden = true;
  $("go").disabled = $("verify").disabled = $("preview").disabled = true;
  syncComposer();
}
function changeScene() {
  const choice = $("scene").value;
  const current = library?.items.find((t) => t.id === library.current);
  if (!current || choice === current.scene) return;
  $("scene").value = current.scene;
  if (busy() || !latest || offline) return;
  // A scene is a new simulator, never a relabeling of an active run.
  if ($("chat").childElementCount || current.title || current.pinned || latest.status !== "ready") {
    editTask(false, { scene: choice, seed: choice === "Stack" ? 1203 : 2702 }, true);
    return;
  }
  startTask({ scene: choice, seed: choice === "Stack" ? 1203 : 2702 }, true);
}
function applyTask() {
  if (!editing && (!$("number").checkValidity() || !$("number").value))
    return $("number").reportValidity();
  if (busy()) return;
  const title = $("taskTitle").value.trim();
  if (editing && !title) return;
  $("edit").close();
  if (editing) {
    studio({ studio: "rename", target: library.current, title });
    return;
  }
  startTask(
    {
      title,
      seed: +$("number").value,
      scene: $("sceneChoice").value,
      order:
        $("sceneChoice").value === "PickPlaceAll"
          ? JSON.parse($("sceneChoice").dataset.order)
          : null,
    },
    $("edit").dataset.preserveDraft === "true",
  );
}
function preferences(voiceOpen = false) {
  const dialog = $("preferences");
  $("astraConfig").open = !voiceOpen && !$("astraConfig").hidden;
  $("voice").open = voiceOpen;
  dialog.showModal();
  dialog.scrollTop = 0;
  if (voiceOpen) {
    const control = $("continuousControls").hidden ? $("mic") : $("continuous");
    control.scrollIntoView({ block: "center" });
    if (!control.disabled) control.focus({ preventScroll: true });
  }
}
function toggleSidebar() {
  if (document.body.classList.contains("focus")) focusWorkspace(false);
  if (innerWidth <= 930 || document.body.classList.contains("execution"))
    document.body.classList.toggle("reveal");
  else document.body.classList.toggle("collapsed");
}
function commandMenu() {
  const q = $("query");
  q.value = "";
  q.placeholder = tr("Find a task or command", "搜索任务或命令");
  const list = [
    [
      latest?.goal === "sort" ? tr("Preview pick", "预览抓取") : tr("Preview stack", "预览堆叠"),
      () => $("preview").click(),
    ],
    ...(latest?.goal === "sort"
      ? []
      : [[tr("Hover over green", "预览悬停"), () => $("hover").click()]]),
    [
      latest?.goal === "sort" ? tr("Check bins", "检查分区") : tr("Check current task", "检查当前任务"),
      () => $("verify").click(),
    ],
    [
      tr("Camera", "相机"),
      () => {
        showWorkspace(true);
        switchView("rgb");
      },
    ],
    [tr("Settings", "设置"), () => preferences()],
    [tr("Reset scene", "重置场景"), () => $("reset").click()],
  ];
  if (library) list.unshift([tr("New task", "新建任务"), () => editTask()]);
  for (const t of library?.items || []) {
    if (t.started !== false || t.id === library.current)
      list.push([titleFor(t), () => openTask(t)]);
  }
  let index = 0;
  function filter() {
    index = 0;
    $("choices").replaceChildren(
      ...list
        .filter(([s]) => s.toLowerCase().includes(q.value.trim().toLowerCase()))
        .map(([s, act], i) => {
          const b = document.createElement("button");
          b.textContent = s;
          b.classList.toggle("selected", i === 0);
          b.onclick = () => {
            $("commands").close();
            act();
          };
          return b;
        }),
    );
  }
  q.oninput = filter;
  q.onkeydown = (e) => {
    const all = $("choices").children;
    if (!all.length) return;
    if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      all[index].click();
    }
    if (["ArrowUp", "ArrowDown"].includes(e.key)) {
      e.preventDefault();
      all[index].className = "";
      index = (index + (e.key === "ArrowUp" ? -1 : 1) + all.length) % all.length;
      all[index].className = "selected";
      all[index].scrollIntoView({ block: "nearest" });
    }
  };
  filter();
  $("commands").showModal();
  q.focus();
}
function nativeAction(action) {
  if (action === "stop") {
    if (!recording) $("stop").click();
    return;
  }
  if (recording || document.querySelector("dialog[open]")) return;
  if (action === "new" && library) editTask();
  if (action === "commands" && !recording) commandMenu();
  if (action === "settings") preferences();
  if (action === "sidebar") toggleSidebar();
}
function initWorkspace() {
  document.querySelectorAll("[data-icon]").forEach((i) => i.replaceWith(glyph(i.dataset.icon)));
  document.body.classList.toggle("review", !!recording);
  showWorkspace(!!recording);
  $("sidebar").onclick = toggleSidebar;
  $("scene").onchange = changeScene;
  $("showStage").onclick = () => showWorkspace($("workspace").hidden);
  $("arrange").onclick = $("composerStatus").querySelector("button").onclick = () =>
    showWorkspace(true);
  $("preferences").addEventListener("close", () => {
    $("astraKey").value = "";
    $("key").value = "";
  });
  // A modal makes the header inert. Keep the same stop action within reach.
  if (!recording) {
    for (const dialog of document.querySelectorAll("dialog")) {
      const stop = $("stop").cloneNode(true);
      stop.removeAttribute("id");
      stop.className = "dialog-stop";
      stop.disabled = false;
      stop.onclick = () => {
        $("stop").click();
        dialog.close();
      };
      dialog.append(stop);
    }
  }
  $("new").onclick = () => editTask();
  $("title").onclick = () => library && editTask(true);
  $("pin").onclick = () => studio({ studio: "pin", target: library.current });
  $("pastPin").onclick = () => {
    studio({ studio: "pin", target: picked.id });
    $("pastPin").setAttribute("aria-pressed", $("pastPin").getAttribute("aria-pressed") !== "true");
  };
  $("apply").onclick = applyTask;
  $("edit").onkeydown = (e) => {
    if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      applyTask();
    }
  };
  $("history").onclose = () => {
    $("past").src = "about:blank";
  };
  $("duplicate").onclick = () => {
    $("history").close();
    editTask(false, picked);
  };
  $("palette").onclick = $("shortcuts").onclick = commandMenu;
  $("toggleLog").onclick = $("closeLog").onclick = () => {
    setLog($("log").hidden);
  };
  $("expand").onclick = () => focusWorkspace(!document.body.classList.contains("focus"));
  $("settings").onclick = $("assistant").onclick = () => preferences();
  $("audio").onclick = () => preferences(true);
  $("theme").onclick = () => {
    document.documentElement.classList.toggle("light");
    savePrefs();
  };
  $("planOnly").onchange = savePrefs;
  $("testAstra").onclick = testAstra;
  $("cancelModel").onclick = () => cancelAstra();
  $("retryModel").onclick = () => retryAstra();
  $("saveAstra").onclick = saveAstraConfig;
  $("importAstra").onclick = importAstraKey;
  $("clearAstra").onclick = () => {
    cancelAstra(false);
    const id = "clear-" + Date.now();
    nativeAstra()?.postMessage({ action: "clear", id });
    $("astraStatus").textContent = tr("Removing key…", "正在移除 Key…");
  };
  if (!nativeAstra()) $("model").querySelector('[value="astra"]').disabled = true;
  $("model").onchange = () => {
    cancelAstra(false);
    voice?.close();
    resetAstraConversation();
    if ($("model").value === "astra" && !nativeAstra()) $("model").value = "";
    const online = $("model").value === "realtime";
    const astra = $("model").value === "astra";
    $("astraConfig").hidden = !astra;
    $("continuous").disabled = online;
    $("astraConfig").open = astra;

    if (astra && !astraReady && !$("astraEndpoint").value) setAstraState(window.roboAstraConfig);
    $("assistant").querySelector("span").textContent = astra
      ? "GPT-6.3 Astra"
      : online
        ? "Realtime"
        : tr("Local assistant", "本地助手");
    if (online) $("voice").open = true;
    savePrefs();
  };
  $("hover").onclick = () => {
    voice?.interrupt();
    setDraft(null);
    send("preview", {
      goal: "hover",
      target: "green",
      source: "button",
      frame: latest.frame,
      text: tr("Preview hover over green", "预览悬停在绿块上方"),
    });
    switchView("detail");
  };
  $("choose").onclick = () => {
    showWorkspace(true);
    switchView("top");
    say(tr("Click a clear spot inside the dashed line.", "请点选虚线内的空位。"));
  };
  $("number").required = true;
  document
    .querySelectorAll("[data-view]")
    .forEach((b) => (b.onclick = () => switchView(b.dataset.view)));
  document
    .querySelectorAll("[data-dismiss]")
    .forEach((b) => (b.onclick = () => b.closest("dialog").close()));
  document.querySelectorAll("dialog").forEach((d) =>
    d.addEventListener("click", (e) => {
      if (
        e.target === d &&
        (e.clientX < d.getBoundingClientRect().left || e.clientX > d.getBoundingClientRect().right)
      )
        d.close();
    }),
  );
  document
    .querySelector("main")
    .addEventListener("pointerdown", () => document.body.classList.remove("reveal"));
  $("words").onkeydown = (e) => {
    if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229 && !e.shiftKey) {
      e.preventDefault();
      e.target.form.requestSubmit();
    }
  };
  window.addEventListener("keydown", (e) => {
    if (!e.metaKey && !e.ctrlKey) return;
    const action = { n: "new", k: "commands", b: "sidebar", ",": "settings" }[e.key.toLowerCase()];
    if (action) {
      e.preventDefault();
      nativeAction(action);
    }
  });
  if (recording?.hasAttribute("data-history")) {
    const [language, theme] = location.hash.slice(1).split("/");
    if (language) zh = language === "zh-CN";
    document.documentElement.classList.toggle("light", theme !== "dark");
  }
  if (!recording) {
    try {
      const saved = JSON.parse(localStorage.getItem("robo") || "null") || window.roboPrefs;
      if (saved) {
        zh = saved.zh;
        if (["", "astra", "realtime"].includes(saved.assistant)) $("model").value = saved.assistant;
        document.documentElement.classList.toggle("light", !!saved.light);
        $("planOnly").checked = !!saved.plan;
      }
    } catch {}
  }
  if (!recording) $("model").dispatchEvent(new Event("change"));
  switchView("rgb");
}
function savePrefs() {
  if (recording) return;
  const prefs = {
    zh,
    light: document.documentElement.classList.contains("light"),
    plan: $("planOnly").checked,
    assistant: $("model").value,
  };
  try {
    localStorage.setItem("robo", JSON.stringify(prefs));
  } catch {}
  window.webkit?.messageHandlers?.prefs?.postMessage(prefs);
}
