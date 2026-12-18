// Presentation of measured targets and observations. No motion can begin here.
function targetName(c) {
  return c === "red" ? tr("1 · Red", "1 号红块") : tr("2 · Green", "2 号绿块");
}
function setDraft(cmd) {
  tentative = cmd;
  const draft = $("draft");
  draft.hidden = !cmd?.goal;
  if (!draft.hidden) {
    draft.textContent =
      tr("Preview only  ·  ", "仅预览  ·  ") +
      (cmd.goal === "stack"
        ? tr("Stack 1 → 2", "堆叠 1 → 2")
        : cmd.goal === "pick"
          ? tr("Pick up and hold ", "拿起并保持") + targetName(cmd.object || cmd.target || "red")
          : cmd.goal === "place_on"
            ? targetName(cmd.object || "red") + tr(" on ", "放到") + targetName(cmd.support || "green")
            : cmd.target
              ? targetName(cmd.target)
              : label(cmd.goal));
  }
  for (const [pin, color] of [
    ["pinRed", "red"],
    ["pinGreen", "green"],
  ]) {
    $(pin).classList.toggle(
      "proposed",
      !!cmd &&
        (cmd.target === color ||
          cmd.object === color ||
          cmd.support === color ||
          cmd.goal === "stack"),
    );
  }
  draw();
}
function listenState(id) {
  $("listening").hidden = !id;
  $("audio").setAttribute("aria-pressed", String(!!id));
  const native = ["dictate", "listening", "finishing"].includes(id);
  $("dictate").querySelector("span").textContent = native
    ? tr("Finish", "说完了")
    : tr("On device", "本机听写");
  const states = {
    continuous: tr("Preparing microphone…", "正在准备麦克风…"),
    waiting: tr("Conversation · listening", "连续对话 · 在听"),
    hearing: tr("Hearing you…", "正在听你说…"),
    pause: tr("Listening…", "等你说完…"),
    transcribing: tr("Transcribing locally…", "本机转写中…"),
  };
  $("continuous").textContent = states[id]
    ? tr("End conversation", "结束连续对话")
    : tr("Start conversation", "连续对话");
  if (states[id]) {
    $("listenText").textContent = states[id];
    return;
  }
  if (native) {
    $("listenText").textContent =
      id === "listening"
        ? tr("Listening locally · tap Finish", "本机正在听 · 说完后再点一次")
        : id === "finishing"
          ? tr("Transcribing…", "正在转写…")
          : tr("Preparing on-device speech…", "正在准备本机听写…");
    return;
  }
  $("listenText").textContent =
    id === "rtc"
      ? tr("Realtime · mic & camera", "Realtime · 麦克风与仿真画面")
      : tr("Browser mic", "浏览器收音");
  if (!id) setDraft(null);
}
function select3D(which, frame, x, y) {
  if (offline || recording || !latest || pending) return;
  if (which === "stop" || busy()) return $("stop").click();
  if (frame !== latest || latest.locked) return;
  voice.interrupt();
  setDraft(null);
  const origin = { frame: frame.frame, source: "pointer" };
  if (which === "table") send("table", { ...origin, x, y });
  else if (frame.targets?.[which])
    send("preview", {
      ...origin,
      goal: "hover",
      target: which,
      text: tr("Preview hover · ", "预览悬停 · ") + targetName(which),
    });
}
function projectLabels(frame, red, green) {
  if (frame !== latest) return;
  for (const [id, color, pos, other] of [
    ["pinRed", "red", red, green],
    ["pinGreen", "green", green, red],
  ]) {
    const pin = $(id);
    pin.hidden = !pos;
    if (!pos) continue;
    const left = other
      ? pos[0] < other[0] || (pos[0] === other[0] && color === "red")
      : color === "red";
    pin.classList.toggle("left", left);
    pin.style.left = pos[0] + "px";
    pin.style.top = pos[1] + "px";
    pin.title = targetName(color);
    pin.setAttribute("aria-label", pin.title);
    pin.disabled = !!recording || offline || (frame.locked && frame.status !== "running");
    pin.onclick = () => select3D(color, frame);
  }
}

let sample, runCard, activeStep, jumpTo;
function resetEvidence() {
  sample = runCard = activeStep = null;
  $("progress").hidden = true;
  $("lastMove").textContent = "";
}
// Keep the event stream authoritative. These are the simulator's actual
// commands and receipts, never executable code generated for display.
function commandDetails(card) {
  const details = document.createElement("details");
  details.className = "commands-card";
  const summary = document.createElement("summary");
  summary.textContent = tr("Motion commands", "动作指令");
  const code = document.createElement("pre");
  code.setAttribute("tabindex", "0");
  const copy = document.createElement("button");
  copy.type = "button";
  copy.textContent = tr("Copy JSON", "复制 JSON");
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      copy.textContent = tr("Copied", "已复制");
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      window.getSelection().removeAllRanges();
      window.getSelection().addRange(range);
      copy.textContent = tr("Selected · press ⌘C", "已选中 · 按 ⌘C 复制");
    }
  };
  details.append(summary, code, copy);
  card.append(details);
  return (rows) => {
    code.textContent = JSON.stringify(
      rows.map(({ command, receipt }) => ({
        phase: command.phase,
        frame: command.frame,
        parameters: command.parameters,
        receipt: receipt
          ? { frame: receipt.frame, status: receipt.text, error_m: receipt.error_m }
          : null,
      })),
      null,
      2,
    );
    copy.textContent = tr("Copy JSON", "复制 JSON");
  };
}
function recordEvidence(e) {
  if (e.kind === "frame") {
    sample = e;
    return;
  }
  if (e.kind === "connected") {
    resetEvidence();
    return;
  }
  const area = $("messages");
  const follow = area.scrollHeight - area.clientHeight - area.scrollTop < 85;
  if (e.kind === "command") {
    if (!runCard) {
      const card = message("", "motion");
      const heading = document.createElement("div");
      const strip = document.createElement("div");
      strip.className = "steps";
      card.append(heading, strip);
      runCard = { card, heading, strip, rows: [], start: sample, update: commandDetails(card) };
      $("lastMove").textContent = "";
    }
    const index = runCard.rows.length + 1;
    const count = latest?.phases?.length || (e.phase === "hover" ? 1 : phases.length);
    $("progress").hidden = false;
    $("stepCount").textContent = index + " / " + count + "    " + label(e.phase);
    runCard.heading.textContent = tr("Executing", "执行中") + "  ·  " + $("stepCount").textContent;
    const btn = document.createElement("button");
    btn.textContent = label(e.phase);
    btn.className = "now";
    btn.disabled = true;
    runCard.strip.append(btn);
    activeStep = { btn, phase: e.phase, first: sample, start: e.time, command: e };
    runCard.rows.push(activeStep);
    runCard.update(runCard.rows);
  }
  if (e.kind === "receipt" && activeStep) {
    const { btn } = activeStep;
    activeStep.end = sample;
    activeStep.receipt = e;
    runCard.update(runCard.rows);
    btn.className = e.text === "completed" && e.observed !== false ? "ok" : "miss";
    const error = e.error_m == null ? "" : " · " + (1000 * e.error_m).toFixed(1) + " mm";
    btn.title = "F" + (e.before ?? activeStep.first?.frame) + " → F" + e.frame + error;
    $("lastMove").textContent = btn.title;
    activeStep = null;
  }
  if (e.kind === "preview") $("progress").hidden = true;
  if (e.kind === "stopping" && e.text === "Plan complete") return;
  if (
    runCard &&
    (e.kind === "settled" ||
      e.kind === "result" ||
      e.kind === "unconfirmed" ||
      (e.kind === "stopped" &&
        ["Operator stop", "Target changed", "Session closed"].includes(e.text)))
  ) {
    const run = runCard;
    if (activeStep) {
      activeStep.btn.className = "miss";
      activeStep.end = sample;
    }
    run.heading.textContent =
      (e.item ? itemName(e.item) + " · " : "") +
      label(e.kind === "settled" ? "passed" : e.kind === "result" ? e.status : e.kind) +
      "  ·  " +
      (e.time - run.rows[0].start).toFixed(2) +
      " s";
    run.end = sample;
    run.verdict = e;
    const review = document.createElement("button");
    review.className = "inspect";
    review.append(glyph("activity"), tr("Compare before & after", "对比执行前后"));
    review.onclick = () => inspect(run);
    run.card.insertBefore(review, run.card.querySelector(".commands-card"));
    for (const row of run.rows) {
      row.btn.disabled = false;
      row.btn.onclick = () => inspect(run, row);
    }
    runCard = activeStep = null;
  }
  if (follow && ["command", "result", "stopped", "unconfirmed"].includes(e.kind))
    area.scrollTop = area.scrollHeight;
}
// Reuse the exact camera samples already delivered in the event stream.
function inspect(run, step = null) {
  if (!recording && ["running", "stopping"].includes(latest?.status))
    return say(tr("Stop motion first", "请先停止机械臂"));
  const dlg = $("inspection");
  $("inspectTitle").textContent = step ? label(step.phase) : tr("Motion review", "动作复盘");
  $("compare").replaceChildren(
    ...[step?.first || run.start, step?.end || run.end].map((f, i) => {
      const item = document.createElement("button");
      if (!f) return item;
      const img = document.createElement("img");
      img.src = "data:image/jpeg;base64," + f.image;
      img.alt = "F" + f.frame;
      const desc = document.createElement("span");
      desc.textContent =
        (i ? tr("After", "结束") : tr("Before", "开始")) +
        " · F" +
        f.frame +
        " · " +
        f.time.toFixed(2) +
        " s";
      item.append(img, desc);
      if (jumpTo)
        item.onclick = () => {
          dlg.close();
          jumpTo(f.time);
        };
      else item.disabled = true;
      return item;
    }),
  );
  $("inspectSteps").replaceChildren(
    ...[null, ...run.rows].map((row) => {
      const btn = document.createElement("button");
      btn.textContent = row ? label(row.phase) : tr("All", "全程");
      btn.setAttribute("aria-pressed", String(row === step));
      btn.onclick = () => inspect(run, row);
      return btn;
    }),
  );
  const r = step?.receipt;
  const stable = run.verdict.checks?.checks?.find((c) => c.name === "stable_stack");
  const result = stable ? " · " + stable.observed + tr(" stable cycles", " 个稳定周期") : "";
  $("inspectInfo").textContent =
    (step
      ? (r
          ? r.observed === false
            ? tr("Observation failed", "现场验证失败")
            : label(r.text)
          : tr("Interrupted", "中途停止")) +
        (r?.error_m != null
          ? tr(" · Gripper error ", " · 夹爪偏差 ") + (r.error_m * 1000).toFixed(1) + " mm"
          : "")
      : run.heading.textContent + result) +
    (run.verdict.plan_id != null
      ? " · P" + run.verdict.plan_id + " / " + (r?.phase_id ?? run.verdict.phase_id)
      : "") +
    (jumpTo ? tr(" · Click a frame to seek", " · 点击画面跳转回放") : "");
  if (!dlg.open) dlg.showModal();
}
