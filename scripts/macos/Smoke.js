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
    if (!button || button.disabled || button.hidden) throw new Error("Unavailable " + id);
    button.click();
  }
  const ready = (goal) => latest?.status === "preview" && latest.goal === goal;
  click("audio");
  const button = document.getElementById("continuous");
  const bounds = button.getBoundingClientRect();
  if (
    document.elementFromPoint(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2) !== button
  )
    throw new Error("Voice entry is offscreen");
  document.getElementById("preferences").close();
  click("preview");
  await waitFor(() => ready("stack"), "preview");
  click("go");
  await waitFor(() => latest?.status === "running" && latest.cycle > 0, "first motion");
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
  return "stop_ms=" + stopMs + " hover_mm=" + (latest.checks.error_m * 1000).toFixed(2);
})();
