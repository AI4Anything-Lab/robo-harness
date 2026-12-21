// Executed by the installed app only in --smoke-test, in a temporary task library.
// Observe the actual UI. Background WebKit timers may have a one-second minimum.
(async () => {
  const waitFor = (predicate, label, timeoutMs = 15000) =>
    new Promise((resolve, reject) => {
      const observer = new MutationObserver(check);
      const timeout = setTimeout(() => {
        observer.disconnect();
        reject(new Error("Timeout waiting for " + label));
      }, timeoutMs);
      function check() {
        if (!predicate()) return;
        observer.disconnect();
        clearTimeout(timeout);
        resolve();
      }
      observer.observe(document.body, {
        subtree: true,
        childList: true,
        characterData: true,
        attributes: true,
      });
      check();
    });
  function click(id) {
    const button = document.getElementById(id);
    if (!button || button.disabled || !button.getClientRects().length)
      throw new Error("Unavailable " + id);
    button.click();
  }
  const ready = (...goals) =>
    latest?.status === "preview" && goals.includes(latest.goal);
  const workspace = document.getElementById("workspace");
  const words = document.getElementById("words");
  if (!workspace.hidden || !words.getClientRects().length) throw new Error("Missing chat landing");
  function submit(text) {
    words.value = text;
    words.dispatchEvent(new Event("input"));
    click("submit");
  }
  const model = document.getElementById("model");
  const prefs = document.getElementById("preferences");
  click("assistant");
  model.value = "astra";
  model.dispatchEvent(new Event("change"));
  prefs.close();
  submit("看看画面");
  if (!prefs.open || words.value !== "看看画面" || !workspace.hidden)
    throw new Error("Missing configuration lost the draft");
  model.value = "realtime";
  model.dispatchEvent(new Event("change"));
  prefs.close();
  submit("这是什么场景");
  if (words.value !== "这是什么场景" || !workspace.hidden)
    throw new Error("Disconnected voice lost the draft");
  click("assistant");
  model.value = "";
  model.dispatchEvent(new Event("change"));
  prefs.close();
  submit("进度");
  await waitFor(() => document.querySelector("#chat .message.assistant"), "local reply");
  if (!workspace.hidden || latest.status !== "ready") throw new Error("Question started motion");
  click("audio");
  const button = document.getElementById("continuous");
  const bounds = button.getBoundingClientRect();
  if (
    document.elementFromPoint(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2) !== button
  )
    throw new Error("Voice entry is offscreen");
  prefs.close();
  if (!document.getElementById("go").disabled) throw new Error("Run enabled without a plan");
  submit("执行");
  await waitFor(() => /没有待执行计划|No plan to run/.test(document.getElementById("chat").innerText), "no plan reply");
  if (latest.cycle || latest.requested_goal) throw new Error("Empty confirmation started motion");
  submit("Preview picking up the red block without executing it");
  await waitFor(() => ready("pick") && latest.object === "red", "English preview");
  submit("我没让你拿起红块");
  await waitFor(() => latest.status === "cancelled", "indirect denial");
  if (latest.cycle || latest.requested_goal || !document.getElementById("go").disabled)
    throw new Error("Denied motion still executable");
  submit("只预览把红块叠在绿块上，暂时别执行。");
  await waitFor(() => ready("stack", "place_on"), "preview before cancellation");
  const oldPlan = latest.plan_id;
  submit("撤销当前预览，保持现状。");
  await waitFor(() => latest.status === "cancelled", "withdrawn preview");
  if (latest.plan_id <= oldPlan || latest.cycle || latest.requested_goal ||
      latest.path.length || !document.getElementById("go").disabled)
    throw new Error("Withdrawn preview still executable");
  submit("预览堆叠");
  await waitFor(() => ready("stack", "place_on") && !workspace.hidden, "visible preview");
  click("go");
  await waitFor(() => latest?.status === "running" && latest.cycle > 0, "first motion");
  click("showStage");
  if (!workspace.hidden || !document.getElementById("stop").getClientRects().length)
    throw new Error("Stop unavailable in chat");
  const start = performance.now();
  click("stop");
  await waitFor(
    () =>
      latest?.status === "stopped" &&
      document.getElementById("ack").textContent.includes("STOP ACK"),
    "stop receipt",
    5000,
  );
  const stopMs = Math.round(performance.now() - start);
  if (stopMs > 1500) throw new Error("Slow stop receipt " + stopMs + " ms");
  if (workspace.hidden) click("showStage");
  const before = revision;
  click("reset");
  await waitFor(() => latest?.status === "ready" && revision > before, "reset");
  switchView("wide");
  await waitFor(() => !document.getElementById("pinGreen").hidden, "3D target");
  click("pinGreen");
  await waitFor(() => ready("hover") && latest.selected === "green", "fresh 3D target");
  click("go");
  await waitFor(
    () => latest?.status === "passed" && latest.checks?.status === "passed",
    "verified hover",
    45000,
  );
  const commands = document.querySelectorAll(".commands-card pre");
  const observed = JSON.parse(commands[commands.length - 1].textContent);
  if (observed[0].phase !== "hover" || !observed[0].receipt) throw new Error("No hover receipt");
  click("reset");
  await waitFor(() => latest?.status === "ready", "reset for object task");
  submit("拿起1号并保持");
  await waitFor(
    () => latest?.status === "passed" && latest.held === "red",
    "RGB-D held-object verification",
    45000,
  );
  submit("把1号放到2号上");
  await waitFor(
    () =>
      latest?.status === "passed" &&
      latest.checks?.criterion === "observed_object_on_support" &&
      latest.held === null,
    "object-to-object placement",
    60000,
  );
  submit("把2号放到1号上");
  await waitFor(
    () =>
      latest?.status === "passed" &&
      latest.stage === 2 &&
      latest.checks?.criterion === "observed_object_on_support" &&
      latest.checks?.object === "green",
    "reobserved reverse placement",
    90000,
  );
  const placementError = latest.checks?.xy_error_m;
  if (!Number.isFinite(placementError) || placementError >= 0.025)
    throw new Error("Reverse placement lacks an in-tolerance RGB-D measurement");
  submit("拿起1号并保持");
  await waitFor(
    () => latest?.status === "passed" && latest.stage === 2 && latest.held === "red",
    "reobserved occluded pick",
    90000,
  );
  return (
    "stop_ms=" +
    stopMs +
    " place_error_mm=" +
    (placementError * 1000).toFixed(2) +
    " stages=" +
    latest.stage
  );
})();
