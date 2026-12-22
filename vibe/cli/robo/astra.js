// The Astra boundary is deliberately limited to plans this simulator can verify.
function parseAstraPlan(text) {
  let value;
  try {
    value = JSON.parse(text);
  } catch {
    return { error: "invalid_json" };
  }
  if (!value || Object.getPrototypeOf(value) !== Object.prototype) return { error: "invalid_plan" };
  if (value.action === "swap" && Object.hasOwn(value, "after")) {
    const {after, ...exchange} = value;
    if (!Array.isArray(after) || !after.length || parseAstraPlan(JSON.stringify(exchange)).error)
      return {error: "invalid_sequence"};
    for (const goal of after) {
      if (!goal || Object.keys(goal).sort().join(",") !== "action,object,support" ||
          !["pick", "place_on"].includes(goal.action) ||
          parseAstraPlan(JSON.stringify({...goal, x:null, y:null, reply:value.reply})).error)
        return {error: "invalid_sequence"};
    }
    return {plan:value};
  }
  if (["pick", "place_on"].includes(value.action)) {
    if (Object.keys(value).sort().join(",") !== "action,object,reply,support,x,y")
      return { error: "invalid_fields" };
    if (
      typeof value.reply !== "string" ||
      !value.reply.trim() ||
      value.reply.length > 240 ||
      !["red", "green"].includes(value.object) ||
      value.x !== null ||
      value.y !== null
    )
      return { error: "invalid_plan" };
    if (value.action === "pick" && value.support !== null) return { error: "invalid_support" };
    if (
      value.action === "place_on" &&
      (![
        "red",
        "green",
      ].includes(value.support) || value.support === value.object)
    )
      return { error: "invalid_support" };
    return { plan: value };
  }
  if (value.action === "sort") {
    if (
      Object.keys(value).sort().join(",") !== "action,order,reply" ||
      typeof value.reply !== "string" ||
      !value.reply.trim() ||
      value.reply.length > 240 ||
      !Array.isArray(value.order) ||
      value.order.length !== 4 ||
      !value.order.every((x) => typeof x === "string") ||
      [...value.order].sort().join(",") !== "bread,can,cereal,milk"
    )
      return { error: "invalid_order" };
    return { plan: value };
  }
  if (Object.keys(value).sort().join(",") !== "action,reply,target,x,y")
    return { error: "invalid_fields" };
  if (
    !["hover", "stack", "place", "swap", "resume", "answer", "clarify"].includes(value.action) ||
    typeof value.reply !== "string" ||
    !value.reply.trim() ||
    value.reply.length > 240
  )
    return { error: "invalid_plan" };
  if (value.action === "hover") {
    if (!["red", "green"].includes(value.target) || value.x !== null || value.y !== null)
      return { error: "invalid_target" };
  } else if (value.action === "place") {
    if (
      value.target !== null ||
      !Number.isFinite(value.x) ||
      !Number.isFinite(value.y) ||
      value.x <= 0 ||
      value.x >= 1 ||
      value.y <= 0 ||
      value.y >= 1
    )
      return { error: "invalid_destination" };
  } else if (value.action === "stack") {
    if (value.target !== null || value.x !== null || value.y !== null)
      return { error: "invalid_stack" };
  } else if (value.target !== null || value.x !== null || value.y !== null)
    return { error: "invalid_answer" };
  return { plan: value };
}

function pointInPolygon(point, polygon) {
  if (!Array.isArray(point) || point.length !== 2 || !Array.isArray(polygon) || polygon.length < 3)
    return false;
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const a = polygon[i],
      b = polygon[j];
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== 2 || b.length !== 2) return false;
    const crosses =
      a[1] > point[1] !== b[1] > point[1] &&
      point[0] < ((b[0] - a[0]) * (point[1] - a[1])) / (b[1] - a[1]) + a[0];
    if (crosses) inside = !inside;
  }
  return inside;
}

function validateAstraScene(plan, frame) {
  if (["answer", "clarify"].includes(plan.action)) return null;
  if (frame?.goal === "sort") {
    const n = frame.done.length + Number(frame.status === "running");
    if (
      plan.action !== "sort" ||
      !frame.item ||
      frame.proposal ||
      frame.order.slice(0, n).some((x, i) => plan.order[i] !== x)
    )
      return "Only change items after the active pick.";
    return null;
  }
  if (frame?.locked && frame.problem) return frame.problem;
  if (plan.action === "sort" || frame?.status === "running" || frame?.locked)
    return "No editable motion at this phase.";
  if (!frame?.targets || !frame?.overlay) return "The current camera measurements are incomplete.";
  if (plan.action === "resume")
    return frame.interrupted_phase && frame.requested_goal ? null : "No interrupted task to resume.";
  if (frame.recovery) return "Confirm a vertical test lift by resuming the interrupted task, or reset the scene.";
  if (plan.action === "swap")
    return !frame.held && !frame.recovery && ["red","green"].every(c=>frame.targets[c] && frame.targets[c][2]>=0.83 && frame.targets[c][2]<=0.865)
      ? null : "Swap needs two visible blocks resting separately on the table.";
  const accessible = (color) => !!frame.targets[color] || frame.reobserve === color ||
    (frame.verified_on?.[1]===color && !!frame.targets[frame.verified_on[0]]);
  if (plan.action === "hover" && !frame.targets[plan.target])
    return "That block is not clearly visible in the current camera view.";
  if (plan.action === "pick") {
    if (!accessible(plan.object))
      return "The requested block is not clearly visible in the current camera view.";
    if (frame.held) return "The gripper already holds a block. Place it before picking another.";
  }
  if (plan.action === "place_on") {
    if (!frame.targets[plan.support])
      return "The requested support block is not clearly visible in the current camera view.";
    if (frame.held && frame.held !== plan.object)
      return "The gripper holds a different block. Resolve the held object first.";
    if (!frame.held && !accessible(plan.object))
      return "The requested block is not clearly visible in the current camera view.";
    if (frame.held === plan.support)
      return "The held block cannot be used as its own support.";
  }
  if (plan.action === "stack" && (!frame.targets.green || (!accessible("red") && frame.held!=="red") || (frame.held && frame.held!=="red")))
    return "Both blocks must be clearly visible before planning a stack.";
  if (plan.action === "place") {
    const point = [plan.x, plan.y],
      overlay = frame.overlay;
    if (!pointInPolygon(point, overlay.table))
      return "The proposed placement point is outside the visible table area.";
    const distance = (other) =>
      Array.isArray(other) && other.length === 2
        ? Math.hypot(point[0] - other[0], point[1] - other[1])
        : Infinity;
    if (distance(overlay.red) < 0.06 || distance(overlay.green) < 0.06)
      return "The proposed placement point is too close to a block.";
    if (distance(overlay.hand) < 0.08)
      return "The proposed placement point is too close to the robot arm.";
  }
  return null;
}

let astraReady = false,
  astraRequest = null,
  astraAfterStop = null,
  astraSequence = 0;
let astraConversation = [],
  astraRetry = null,
  astraTest = null,
  astraBase = "";
function service(text, active = false, retry = false) {
  $("service").hidden = !text;
  $("network").textContent = text;
  $("cancelModel").hidden = !active;
  $("retryModel").hidden = !retry;
}
function failure(result) {
  const messages = {
    credentials: tr("Check ~/.robo/auth.json and its permissions.", "请检查 ~/.robo/auth.json 及其权限。"),
    missing: tr("Enter an API key first.", "请先输入 API Key。"),
    legacy: tr("Import failed. Enter your key and save locally.", "导入失败，请输入密钥并保存到本机。"),
    key_timeout: tr("Reading credentials timed out. Try again.", "读取密钥超时，请重试。"),
    saving: tr("Wait for the key to finish saving.", "请等待密钥保存完成。"),
    changed: tr("Connection settings changed. Try again.", "连接设置已变更，请重试。"),
    auth: tr("Check the API key and model access", "检查密钥和模型权限"),
    limit: tr("Rate limited · retry later", "请求限流，请稍后重试"),
    timeout: tr("Timed out", "请求超时"),
    upstream: tr("Service unavailable", "模型服务不可用"),
    invalid: tr("Invalid model response", "模型回复无效"),
    network: tr("Check connection and URL", "检查网络和地址"),
    request: tr("Check endpoint and model", "检查接口地址和模型"),
  };
  return [
    messages[result.code] || result.error || messages.invalid,
    result.status ? "HTTP " + result.status : "",
  ]
    .filter(Boolean)
    .join(" · ");
}
function latency(r) {
  return [
    Number.isFinite(r.key_ms) ? tr("Key file ", "密钥文件 ") + r.key_ms + " ms" : "",
    Number.isFinite(r.ms) ? tr("Network ", "网络 ") + r.ms + " ms" : "",
    Number.isFinite(r.tokens) ? r.tokens + " tokens" : "",
  ]
    .filter(Boolean)
    .join(" · ");
}
function testAstra() {
  if (astraTest) {
    cancelAstra(false);
    return;
  }
  if (!astraReady || $("astraEndpoint").value.trim() !== astraBase || $("astraKey").value) {
    $("health").textContent = tr("Save settings first", "请先保存设置");
    return;
  }
  cancelAstra(false);
  astraTest = "check-" + ++astraSequence;
  $("health").textContent = tr("Text only · checking…", "仅发送测试文本…");
  $("testAstra").textContent = tr("Cancel", "取消");
  nativeAstra().postMessage({ action: "check", id: astraTest, prompt: "Return OK.", image: "" });
}
function retryAstra() {
  const r = astraRetry;
  if (!r || r.task !== (library?.current ?? "")) return;
  askAstra(r.text, r.source, false, r.answerOnly);
}
function compatibleFrame(active, frame, task) {
  if (
    !frame ||
    active.task !== task ||
    active.seed !== frame.seed ||
    active.goal !== frame.goal ||
    active.plan_id !== frame.plan_id ||
    active.phase_id !== frame.phase_id ||
    active.proposal_id !== frame.proposal_id
  )
    return false;
  // Only the matching in-flight request can cross a verified review stop.
  if (
    active.review_id &&
    frame.review_id === active.review_id &&
    active.goal === "sort" &&
    active.status === "running" &&
    frame.status === "stopped" &&
    frame.revision === active.revision + 1 &&
    !frame.locked
  )
    return frame.frame >= active.frame;
  if (active.revision !== frame.revision || active.status !== frame.status) return false;
  return frame.status === "running" ? frame.frame >= active.frame : frame.frame === active.frame;
}
function modelNote(text) {
  if (!recording) astraEchoes.set(text, (astraEchoes.get(text) || 0) + 1);
  send("note", { source: "model", text });
}
function resetAstraConversation() {
  astraConversation = [];
  astraEchoes.clear();
  astraRetry = null;
  service("");
}
function confirmAstraStop(receipt) {
  if (!astraAfterStop) return;
  if (receipt && (receipt.revision <= astraAfterStop.afterRevision || receipt.text && receipt.text!=="Operator stop")) return;
  astraAfterStop.acknowledged = true;
  astraAfterStop.ackFrame = receipt?.frame;
  astraAfterStop.ackRevision = receipt?.revision;
}
function takeAstraAfterStop(frame, task) {
  if (!astraAfterStop?.acknowledged) return null;
  if (astraAfterStop.task !== task) {
    astraAfterStop = null;
    return null;
  }
  if (!frame || ["running", "stopping", "unconfirmed", "failed"].includes(frame.status))
    return null;
  if (astraAfterStop.ackFrame!=null && (frame.status!=="stopped" || frame.frame<=astraAfterStop.ackFrame ||
      frame.revision!==astraAfterStop.ackRevision)) return null;
  const request = astraAfterStop;
  astraAfterStop = null;
  return request;
}
const astraEchoes = new Map();
function consumeAstraEcho(text) {
  const count = astraEchoes.get(text) || 0;
  if (!count) return false;
  if (count === 1) astraEchoes.delete(text);
  else astraEchoes.set(text, count - 1);
  return true;
}
function nativeAstra() {
  return typeof window !== "undefined" && window.webkit?.messageHandlers?.astra;
}
function setAstraState(state = {}) {
  astraReady = !!state.configured;
  astraBase = state.baseURL || "";
  $("health").textContent = tr("Not tested", "尚未测试");
  if (state.baseURL) $("astraEndpoint").value = state.baseURL;
  $("importAstra").hidden = !state.mayImport;
  $("astraStatus").textContent = state.fileError ? failure({code:"credentials"}) : astraReady
    ? tr("Saved locally", "已保存到本机")
    : tr("Add your API key to enable", "添加 API Key 后启用");
}
function endSortReview(request) {
  if (!request?.review_id || request.task !== (library?.current ?? "")) return;
  send("cancel_review", {
    ...sortContext(request),
    source: "system",
    review_id: request.review_id,
  });
}
function cancelAstra(quiet = true) {
  if (astraTest) {
    nativeAstra()?.postMessage({ action: "cancel", id: astraTest });
    astraTest = null;
    $("testAstra").textContent = tr("Test connection", "测试连接");
    $("health").textContent = tr("Cancelled", "已取消");
  }
  if (!astraRequest && !astraAfterStop) return;
  service(tr("Cancelled", "已取消"));
  if (astraRequest) modelNote("Astra · " + tr("Cancelled", "已取消") + " · F" + astraRequest.frame);
  endSortReview(astraRequest);
  if (astraRequest) nativeAstra()?.postMessage({ action: "cancel", id: astraRequest.id });
  if (
    astraRequest &&
    astraConversation.at(-1)?.role === "user" &&
    astraConversation.at(-1)?.text === astraRequest.text
  )
    astraConversation.pop();
  const card = astraRequest?.card;
  if (card) {
    card.textContent = tr("Cancelled", "已取消");
    card.className = "message event";
  }
  astraRequest = null;
  astraAfterStop = null;
  if (quiet) say(tr("Astra request cancelled", "已取消模型请求"));
}
function askAstra(text, source, afterStop=false, answerOnly=false) {
  const bridge = nativeAstra();
  if (!bridge) {
    say(
      tr("Astra is available in the installed Mac app.", "Astra 需要在已安装的 Mac App 中使用。"),
    );
    return false;
  }
  if (!astraReady) {
    say(
      tr("Add an API URL and key in Preferences first.", "请先在偏好设置中填写 API 地址和 Key。"),
    );
    preferences();
    $("astraConfig").open = true;
    return false;
  }
  cancelAstra(false);
  const query = {
    answerOnly,
    text: text.slice(0, 400),
    source,
    task: library?.current ?? "",
    id: "astra-" + Date.now() + "-" + ++astraSequence,
  };
  if (afterStop || latest?.status === "stopping") {
    astraAfterStop = {...query,afterFrame:latest.frame,afterRevision:latest.revision};
    say(tr("Waiting for stop confirmation…", "等待停机确认…"));
    return true;
  }
  return requestAstra(query);
}
function requestAstra(query) {
  const bridge = nativeAstra();
  if (!bridge || !latest) return false;
  if ($("astraEndpoint").value.trim() !== astraBase || $("astraKey").value) {
    say(tr("Save endpoint changes before sending", "发送前请先保存接口设置"));
    return false;
  }
  if (["stopping", "unconfirmed"].includes(latest.status)) {
    say(
      tr(
        "Wait for a safe, confirmed state before asking Astra.",
        "请等待安全、已确认的状态后再请求 Astra。",
      ),
    );
    return false;
  }
  astraRetry = null;
  service(
    tr("Astra · image, text & state · F", "Astra · 图像、文字与状态 · F") + latest.frame,
    true,
  );
  astraEchoes.set(query.text, (astraEchoes.get(query.text) || 0) + 1);
  message(query.text, "user");
  const card = message(tr("Looking at the current scene…", "正在观察当前场景…"), "event");
  if(latest.status==="passed"){
    $("state").textContent=tr("Reviewing request","正在分析新请求");
    $("state").className="";
    $("proof").textContent=tr("No new verification","本次尚未验收");
    $("proof").className="";
  }
  astraConversation.push({ role: "user", text: query.text });
  astraConversation = astraConversation.slice(-8);
  const history = astraConversation.slice(0, -1);
  astraRequest = {
    ...query,
    card,
    ...sortContext(latest),
    revision: latest.revision,
    seed: latest.seed,
    goal: latest.goal,
    status: latest.status,
  };
  if (
    latest.goal === "sort" &&
    latest.status === "running" &&
    latest.order.length - latest.done.length >= 3 &&
    !latest.proposal
  ) {
    astraRequest.review_id = query.id;
    send("review", { ...sortContext(latest), source: "system", review_id: query.id });
  }
  send("note", { source: query.source, text: query.text });
  say(tr("GPT-6.3 Astra · examining frame F", "GPT-6.3 Astra · 正在分析画面 F") + latest.frame);
  bridge.postMessage({
    action: "ask",
    id: query.id,
    prompt: query.text,
    image: latest.image,
    frame: latest.frame,
    seed: latest.seed,
    state: latest.status,
    history,
    scene: latest.requested_goal || latest.goal,
    targets: latest.targets,
    taskState: {
      hand: latest.hand || null, verified_on:latest.verified_on || null, goal:latest.requested_goal || null,
      current_object: latest.goal === "none" ? null : latest.object || null, current_support: latest.support || null,
      requested_object: latest.requested_goal === "swap" ? null : latest.requested_object || null,
      requested_support: latest.requested_support || null,
      reobserve: latest.reobserve || null, remaining_goals: latest.remaining_goals || [],
      goal_index:latest.goal_index ?? 1, goal_count:latest.goal_count ?? 1,
      interrupted_phase:latest.interrupted_phase || null, recovery:latest.recovery || null,
      locked:!!latest.locked, problem:latest.problem || "", stage:latest.stage ?? 1, stages:latest.stages ?? 1,
      measured:latest.checks?.criterion || null,
    },
    hand: latest.hand,
    held: latest.held || "",
    stage: latest.stage ?? 1,
    stages: latest.stages ?? 1,
    order: latest.order || [],
    done: latest.done || [],
    item: latest.item || "",
    locked: latest.order?.slice(0, latest.done.length + Number(latest.status === "running")) || [],
    phase: latest.phase,
  });
  return true;
}
function saveAstraConfig() {
  const bridge = nativeAstra(),
    url = $("astraEndpoint").value.trim(),
    key = $("astraKey").value;
  if (!bridge) {
    say(tr("Use Astra in the installed Mac app.", "请在已安装的 Mac App 中配置 Astra。"));
    return;
  }
  cancelAstra(false);
  const id = "save-" + Date.now() + "-" + ++astraSequence;
  bridge.postMessage({ action: "save", id, baseURL: url, apiKey: key });
  $("astraKey").value = "";
  $("astraStatus").textContent = tr("Saving locally…", "正在保存到本机…");
}
function importAstraKey() {
  if ($("astraEndpoint").value.trim() !== astraBase || $("astraKey").value) {
    $("astraStatus").textContent = tr("Save your changes first.", "请先保存已修改的设置。");
    return;
  }
  cancelAstra(false);
  $("astraStatus").textContent = tr("Allow one Keychain read to import.", "请允许读取一次旧钥匙串。");
  nativeAstra()?.postMessage({ action: "import", id: "import-" + Date.now(), baseURL: astraBase });
}
window.roboAstraState = setAstraState;
window.roboAstraResult = function (result) {
  if (result?.stage) {
    const progress = result.stage === "credentials"
      ? tr("Reading key file", "正在读取密钥文件")
      : tr("Waiting for Astra", "正在等待 Astra 回复");
    if (astraTest && astraTest === result.id) $("health").textContent = progress;
    if (astraRequest && astraRequest.id === result.id)
      service(progress + " · F" + astraRequest.frame, true);
    return;
  }
  if (astraTest && result?.id === astraTest) {
    astraTest = null;
    $("testAstra").textContent = tr("Test connection", "测试连接");
    $("health").textContent =
      (result.ok ? tr("Connected", "已连接") : failure(result)) + " · " + latency(result);
    return;
  }
  if (/^(save|clear|import)-/.test(result?.id)) {
    if (result.ok) {
      resetAstraConversation();
      setAstraState(result);
    } else $("astraStatus").textContent = failure(result);
    return;
  }
  const active = astraRequest;
  if (!active || result?.id !== active.id) return;
  astraRequest = null;
  const metric = "Astra · F" + active.frame + " · " + latency(result);
  function fail(reason, retry) {
    endSortReview(active);
    if (astraConversation.at(-1)?.role === "user") astraConversation.pop();
    active.card.textContent = reason;
    active.card.className = "message bad";
    if(latest.status==="passed" || latest.status==="preview"){
      $("state").textContent=tr("Request declined","本次请求未执行");
      $("proof").textContent=tr("No new verification","本次尚未验收");
      $("go").disabled=true;
    }
    astraRetry = retry ? active : null;
    service(metric + " · " + reason, false, retry);
    modelNote(metric + " · " + reason);
  }
  // A stop concerns the running execution, not the pictured waypoint.
  // Never transfer it across an interruption, a task switch or a new plan.
  if (result.ok && !active.answerOnly && active.status === "running" &&
      latest?.status === "running" && active.task === (library?.current ?? "") &&
      active.seed === latest.seed && active.plan_id != null && active.plan_id === latest.plan_id &&
      active.revision === latest.revision && latest.frame >= active.frame) {
    let decision;
    try { decision = JSON.parse(result.text); } catch { /* normal validation below */ }
    if (decision?.action === "stop") {
      send("stop", { source: "model", text: active.text, correction: true });
      active.card.textContent = tr("Stop requested", "已请求停机");
      service("");
      return;
    }
  }
  if (!compatibleFrame(active, latest, library?.current ?? "")) {
    fail(tr("Expired suggestion · phase changed", "阶段已变，建议已过期"), false);
    return;
  }
  if (!result.ok) {
    fail(failure(result), true);
    return;
  }
  const parsed = parseAstraPlan(result.text);
  if (parsed.error) {
    fail(failure({ code: "invalid" }), true);
    return;
  }
  service(metric);
  $("health").textContent = metric;
  const p = parsed.plan;
  if (active.answerOnly && !["answer", "clarify"].includes(p.action)) {
    fail(tr("Observation requested. No plan created.", "本次只观察，未生成动作计划。"), false);
    return;
  }
  const sceneError = validateAstraScene(p, latest);
  if (sceneError) {
    fail(latest.problem || sceneError, false);
    return;
  }
  if (p.action === "answer" || p.action === "clarify") {
    endSortReview(active);
    if(latest.status==="passed"){
      $("state").textContent=tr("No new motion","本次未运动");
      $("proof").textContent=tr("No new verification","本次无新验收");
    }
    active.card.textContent = p.reply;
    active.card.className = "message assistant";
    astraConversation.push({ role: "assistant", text: p.reply });
    astraConversation = astraConversation.slice(-8);
    modelNote(metric + " · " + p.reply);
    voice?.speak(p.reply);
    return;
  }
  active.card.textContent = p.reply + " · " + tr("Preview only", "仅预览");
  active.card.className = "message assistant";
  astraConversation.push({ role: "assistant", text: p.reply });
  astraConversation = astraConversation.slice(-8);
  modelNote(metric + " · " + p.reply);
  if (active.source === "voice") voice?.speak(active.card.textContent);
  if (p.action === "sort")
    send("propose", {
      ...sortContext(active),
      review_id: active.review_id,
      source: "model",
      text: sortNames(p.order),
      order: p.order,
    });
  else if (p.action === "swap" || p.action==="resume")
    send("preview",{frame:active.frame,goal:p.action,source:"model",after:p.after || [],text:"Astra · "+p.reply});
  else if (p.action === "stack")
    send("preview", {
      frame: active.frame,
      goal: "stack",
      source: "model",
      text: "Astra · Stack 1 → 2",
    });
  else if (p.action === "hover")
    send("preview", {
      frame: active.frame,
      goal: "hover",
      target: p.target,
      source: "model",
      text: "Astra · " + targetName(p.target),
    });
  else if (p.action === "pick" || p.action === "place_on")
    send("preview", {
      frame: active.frame,
      goal: p.action,
      object: p.object,
      support: p.support,
      source: "model",
      text: "Astra · " +
        (p.action === "pick"
          ? tr("Pick up ", "拿起") + targetName(p.object)
          : tr("Place ", "把") + targetName(p.object) + tr(" on ", "放到") + targetName(p.support)),
    });
  else if (p.action === "place")
    send("select", {
      frame: latest.frame,
      x: p.x,
      y: p.y,
      source: "model",
      text: "Astra · " + tr("Place 1 on the table", "将 1 号放到台面"),
    });
};
