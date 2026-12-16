let library = null,
  scene = null,
  view = "wide",
  pending = false,
  editing = false,
  picked = null;
const icons = {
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
  area.classList.add("talking");
  $("chat").append(item);
  if (follow) area.scrollTop = area.scrollHeight;
  return item;
}
function resetChat() {
  resetEvidence();
  setDraft(null);
  $("messages").classList.remove("talking");
  $("chat").replaceChildren();
  $("feed").replaceChildren();
  $("ack").textContent = "";
  say("");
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
      preview: tr("Preview stack", "预览堆叠路径"),
      resume: tr("Run", "执行"),
      verify: tr("Check stack", "检查堆叠"),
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
    if (
      library &&
      !["stop", "resume", "reset", "verify"].includes(e.action) &&
      !library.items.find((t) => t.id === library.current)?.title &&
      ["voice", "text", "realtime"].includes(e.source)
    ) {
      library.items.find((t) => t.id === library.current).title = e.text.slice(0, 72);
      renderTasks();
    }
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
  if (e.kind === "preview")
    message(
      e.text === "hover"
        ? tr(
            "I marked the hover point 10 cm above the block. Run when ready.",
            "已标出方块上方 10 厘米的悬停点。确认后点「执行」。",
          )
        : e.text === "place"
          ? tr(
              "I marked the drop point. Run to move the red block there.",
              "已标出放置点。点「执行」把红块移到这里。",
            )
          : tr(
              "I planned a grasp, transfer and release. Inspect the dashed line in Close view, then run.",
              "已规划抓取、转移和释放。切到近景查看虚线，确认后点「执行」。",
            ),
    );
  if (e.kind === "stopped" && e.text !== "Plan complete")
    message(tr("Stop confirmed at cycle ", "已确认停止，控制周期 ") + e.cycle, "event");
  if (e.kind === "verified") {
    proof(e.checks);
    message($("proof").textContent, e.text === "passed" ? "good" : "bad");
  }
  if (["rejected", "unconfirmed", "fault"].includes(e.kind)) message(e.text, "bad");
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
    .replace(/[?!.。]+$/, "")
    .trim()
    .replace(/\s+/g, " ");
  const help = /^(?:help|how to use|帮助|怎么用|能做什么)$/i.test(text);
  const criteria =
    /^(?:验收标准(?:是什么)?|怎么验收|(?:what are the )?(?:verification )?criteria)$/i.test(text);
  const progress =
    /^(?:请问)?(?:现在|目前|当前)?(?:状态|进度|什么情况|到哪(?:儿|里)?了?|在做什么|哪一步了?|怎么样|完成了吗|顺序(?:是什么)?|下一件是什么|任务进度|进度如何|进度怎么样)$/.test(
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
        "Select a package to move it up. Confirm and press Run.",
        "点物品调整顺序，确认后点执行。",
      );
    return null;
  }
  if (help)
    return tr(
      "Try “preview stack”, “hover over block 2” or pick a spot in Top. Press Esc to interrupt.",
      "试试「预览堆叠」「悬停在 2 号上方」，或在俯视图点选空位。按 Esc 接管。",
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
  if (progress)
    return [
      $("plan").textContent,
      label(f.status),
      label(f.phase),
      $("targets").textContent,
      $("xyz").textContent,
      $("proof").textContent,
    ].join(" · ");
  if (criteria)
    return tr(
      "A stack needs a released red cube resting on green for 20 consecutive stable cycles. " +
        $("proof").textContent,
      "红块要松开并稳定地落在绿块上，连续保持 20 个控制周期。" + $("proof").textContent,
    );
  return null;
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
  $("pastTitle").textContent = titleFor(t);
  $("pastPin").setAttribute("aria-pressed", t.pinned);
  $("past").src = location.pathname + "/history/" + t.id;
  $("history").showModal();
}
function renderTasks() {
  if (!library) return;
  const active = library.items.find((t) => t.id === library.current);
  $("title").textContent = titleFor(active);
  $("pin").setAttribute("aria-pressed", active.pinned);
  const previous = library.items.filter((t) => t.id !== library.current);
  $("tasks").replaceChildren(
    ...[active, ...previous].map((t) => {
      const b = document.createElement("button");
      const s = document.createElement("span");
      s.textContent = titleFor(t);
      b.title =
        s.textContent + " · " + label(t.status) + " · " + new Date(t.created).toLocaleString();
      b.append(glyph(t.pinned ? "star" : "task"), s);
      b.classList.toggle("here", t.id === library.current);
      b.onclick = () => openTask(t);
      return b;
    }),
  );
}
function indexTasks(data) {
  pending = false;
  if (library?.current !== data.current) {
    voice?.close();
    cancelAstra(false);
    resetAstraConversation();
    resetChat();
    revision = 0;
    shown = latest = null;
    imageId++;
    pending = false;
    $("loading").hidden = false;
    $("words").value = "";
    $("stop").disabled = true;
  }
  library = data;
  document.querySelectorAll("[data-library]").forEach((n) => (n.hidden = false));
  renderTasks();
}
function editTask(rename = false, base = null) {
  if (!library || busy() || !latest)
    return say(
      tr(
        "Wait for the current operation or stop it first.",
        "请先等待当前操作完成，或按 Esc 停止。",
      ),
    );
  editing = rename;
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
function applyTask() {
  if (!editing && (!$("number").checkValidity() || !$("number").value))
    return $("number").reportValidity();
  if (busy()) return;
  const title = $("taskTitle").value.trim();
  if (editing && !title) return;
  $("edit").close();
  if (!editing) {
    voice.close();
    $("words").value = "";
  }
  studio({
    studio: editing ? "rename" : "new",
    target: library.current,
    title,
    seed: +$("number").value,
    scene: $("sceneChoice").value,
    order:
      $("sceneChoice").value === "PickPlaceAll" ? JSON.parse($("sceneChoice").dataset.order) : null,
  });
  if (!editing) {
    pending = true;
    $("loading").hidden = false;
    $("go").disabled = true;
  }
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
  if (innerWidth <= 930) document.body.classList.toggle("reveal");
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
      latest?.goal === "sort" ? tr("Check bins", "检查分区") : tr("Check stack", "检查堆叠"),
      () => $("verify").click(),
    ],
    [tr("Camera", "相机"), () => switchView("rgb")],
    [tr("Preferences", "偏好设置"), () => preferences()],
    [tr("Reset scene", "重置场景"), () => $("reset").click()],
  ];
  if (library) list.unshift([tr("New task", "新建任务"), () => editTask()]);
  for (const t of library?.items || []) list.push([titleFor(t), () => openTask(t)]);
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
  if (document.querySelector("dialog[open]")) return;
  if (action === "new" && library) editTask();
  if (action === "commands" && !recording) commandMenu();
  if (action === "settings") preferences();
  if (action === "sidebar") toggleSidebar();
}
function initWorkspace() {
  document.querySelectorAll("[data-icon]").forEach((i) => i.replaceWith(glyph(i.dataset.icon)));
  document.body.classList.toggle("review", !!recording);
  $("tasks").textContent = recording ? "" : tr("Current session", "当前会话");
  $("tasks").style.paddingInline = "5px";
  $("sidebar").onclick = toggleSidebar;
  $("current").onclick = () => {
    document.body.classList.remove("reveal");
    $("words").focus();
  };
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
    $("log").hidden = !$("log").hidden;
  };
  $("expand").onclick = () => document.body.classList.toggle("focus");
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
  $("clearAstra").onclick = () => {
    cancelAstra(false);
    const id = "clear-" + Date.now();
    nativeAstra()?.postMessage({ action: "clear", id });
    $("astraStatus").textContent = tr("Removing key…", "正在移除 Key…");
  };
  $("modelInfo").textContent = tr(
    "Local commands work offline. Astra drafts image-grounded plans. Realtime voice is optional.",
    "本地指令可离线使用。Astra 会根据画面起草计划，Realtime 语音为可选项。",
  );
  $("model").onchange = () => {
    cancelAstra(false);
    voice?.close();
    resetAstraConversation();
    const online = $("model").value === "realtime";
    const astra = $("model").value === "astra";
    $("astraConfig").hidden = !astra;
    $("continuous").disabled = online;
    $("astraConfig").open = astra;
    if (astra && !nativeAstra()) {
      $("modelInfo").textContent = tr(
        "Astra is available in the installed Mac app.",
        "Astra 需要在已安装的 Mac App 中使用。",
      );
      $("model").value = "";
      $("astraConfig").hidden = true;
      return;
    }
    if (astra && !astraReady && !$("astraEndpoint").value) setAstraState(window.roboAstraConfig);
    $("assistant").querySelector("span").textContent = astra
      ? "GPT-6.3 Astra"
      : online
        ? "Realtime"
        : tr("Local assistant", "本地助手");
    if (astra || online) $("voice").open = true;
    savePrefs();
  };
  $("hover").onclick = () => {
    voice?.interrupt();
    setDraft(null);
    send("preview", {
      goal: "hover",
      target: "green",
      source: "text",
      text: tr("Preview green hover", "预览绿块上方悬停"),
    });
    switchView("detail");
  };
  $("choose").onclick = () => {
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
    if (e.key === "Enter" && !e.isComposing && !e.shiftKey) {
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
  $("model").dispatchEvent(new Event("change"));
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
