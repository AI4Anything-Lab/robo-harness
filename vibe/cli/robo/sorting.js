const packages = { can: "罐头", milk: "牛奶", bread: "面包", cereal: "麦片" };
function itemName(item) {
  return tr(item, packages[item] || item);
}
function sortNames(items) {
  return items.map(itemName).join(" → ");
}
function sortContext(f) {
  return { plan_id: f.plan_id, phase_id: f.phase_id, proposal_id: f.proposal_id, frame: f.frame };
}
function parseOrder(text, f) {
  // Match complete affirmative clauses, never a bag of item names. Unknown
  // qualifiers (including negations and conditions) invalidate the proposal.
  if (text.length > 400) return null;
  const s = text.normalize("NFKC").toLowerCase().trim().replace(/[.!?。！？]+$/, "").trim();
  const aliases = Object.assign(Object.create(null), {罐头:"can", 易拉罐:"can", 牛奶:"milk", 面包:"bread", 麦片:"cereal", ...Object.fromEntries(Object.keys(packages).map(k => [k,k]))});
  const locked = f.order.slice(0, f.done.length + Number(f.status === "running"));
  const sequence = s.split(/\s*(?:→|->|[,、;]|\bthen\b)\s*|\s+/).filter(Boolean).map(word => aliases[word]);
  if (sequence.length === 4 && sequence.every(Boolean) && new Set(sequence).size === 4)
    return locked.every((item, i) => sequence[i] === item) ? sequence : null;
  const zhItem = "(罐头|易拉罐|牛奶|面包|麦片)";
  const enItem = "(can|milk|bread|cereal)";
  const nextChinese = new RegExp("^(?:请)?(?:下一件(?:换成|改成|是|先拿)?|先拿|先抓)" + zhItem + "$|^(?:请)?" + zhItem + "(?:下一件|优先|先拿|先抓)$");
  const lastChinese = new RegExp("^(?:请)?(?:把|将)?" + zhItem + "(?:放到|排到|放在|排在)?最后$|^(?:请)?最后(?:一件)?(?:是|放|拿)?" + zhItem + "$");
  const english = new RegExp("^(?:(?:(?:can|could|would|will) you )?(?:please )?(?:put|move|place|make) )?(?:the )?" + enItem + " (next|first|last)$|^(next|first|last) (?:the )?" + enItem + "$");
  let next, last;
  const clauses = s.split(/[,;。]|\band\b/).map(part => part.trim());
  if (clauses.length > 2 || clauses.some(part => !part)) return null;
  for (const clause of clauses) {
    let item, position;
    const front = clause.match(nextChinese), back = clause.match(lastChinese), en = clause.match(english);
    if (front) { item = aliases[front[1] || front[2]]; position = "next"; }
    else if (back) { item = aliases[back[1] || back[2]]; position = "last"; }
    else if (en) { item = en[1] || en[4]; position = (en[2] || en[3]) === "last" ? "last" : "next"; }
    else if (clauses.length === 1 && aliases[clause]) { item = aliases[clause]; position = "next"; }
    else return null;
    if (locked.includes(item) || item === next || item === last) return null;
    if (position === "next") {
      if (next) return null;
      next = item;
    } else {
      if (last) return null;
      last = item;
    }
  }
  const rest = f.order.slice(locked.length).filter(item => item !== next && item !== last);
  return [...locked, ...(next ? [next] : []), ...rest, ...(last ? [last] : [])];
}
function sortRecoveryHint(f) {
  if (f.goal !== "sort" || !f.locked || !["stopped", "failed"].includes(f.status)) return null;
  return tr(
    "Motion has stopped. The current grip cannot be safely resumed. Click Reset scene in the workspace, preview the order again and press Run. Previous results remain in the conversation.",
    "机械臂已停止，当前夹持状态不支持直接续作。请点执行画面中的「重置场景」，重新预览顺序并执行。已有验收记录保留在对话中。",
  );
}
function sortingPanel(f) {
  const sort = f.goal === "sort";
  $("sortPanel").hidden = !sort;
  document.body.classList.toggle("sorting", sort);
  $("arrange").hidden = !sort;
  if (!library) $("scene").value = sort ? "PickPlaceAll" : "Stack";
  $("verify").textContent = sort ? tr("Check bins", "检查分区") : tr("Check current task", "检查当前任务");
  $("preview").querySelector("span").textContent = sort
    ? tr("Preview the next pick", "预览下一件抓取")
    : tr("Preview a stack", "预览堆叠");
  $("words").placeholder = sort
    ? tr("Try “cereal next”", "输入任务，例如「下一件麦片」")
    : tr("Try “hover over block 2”", "输入任务，例如「悬停在 2 号上方」");
  if (!sort) return;
  if (view !== "rgb") switchView("rgb");
  if (!library && !recording) $("title").textContent = tr("Sort four items", "四件分拣");
  $("targets").textContent = tr("Verified ", "已验收 ") + f.done.length + " / 4";
  $("plan").textContent = f.item
    ? (f.status === "running" ? tr("Sorting ", "正在分拣 ") : tr("Next · ", "下一件 · ")) +
      itemName(f.item)
    : tr("All four placed", "四件已放置");
  const n = f.done.length + Number(f.status === "running");
  const signature = JSON.stringify([
    zh,
    f.order,
    n,
    f.done.length,
    !!f.proposal,
    !!f.review_id,
    f.status,
    f.locked,
  ]);
  if ($("items").dataset.key !== signature) {
    $("items").dataset.key = signature;
    $("items").replaceChildren(
      ...f.order.map((item, i) => {
        const button = document.createElement("button");
        button.textContent = (i < f.done.length ? "✓" : i + 1) + " · " + itemName(item);
        button.className = i < f.done.length ? "good" : item === f.item ? "next" : "";
        button.title = tr("Make next · ", "设为下一件 · ") + itemName(item);
        button.disabled =
          !!recording ||
          i <= n ||
          !!f.proposal ||
          !!f.review_id ||
          offline ||
          (f.locked && f.status !== "running");
        button.onclick = () => {
          const order = latest.order.filter((x) => x !== item);
          order.splice(n, 0, item);
          send("propose", { ...sortContext(latest), order, text: sortNames(order) });
        };
        return button;
      }),
    );
  }
  const held = f.status === "stopped" && (f.proposal || f.review_id);
  $("proposal").hidden = !f.proposal;
  if (held)
    $("state").textContent = f.review_id
      ? tr("Waiting for Astra", "已停稳，等待模型")
      : tr("Awaiting review", "已停稳，等待确认");
  if (f.proposal) {
    $("orderText").textContent =
      (f.approved ? tr("Queued · ", "已排队 · ") : tr("Proposed · ", "待确认 · ")) +
      sortNames(f.proposal);
    $("approve").hidden = f.approved;
    $("discard").textContent = held ? tr("Keep order", "保留原顺序") : tr("Discard", "撤销");
    for (const action of ["approve", "discard"])
      $(action).onclick = () => send(action, sortContext(latest));
  }
  $("go").disabled ||= !!f.proposal || !!f.review_id;
  $("preview").disabled ||= !!f.proposal || !!f.review_id || f.status === "running";
  $("hint").textContent = recording
    ? tr("Offline replay", "离线回放")
    : held
      ? f.review_id
        ? tr(
            "Cancel the request to keep the original order.",
            "取消请求可保留原顺序，点继续再启动。",
          )
        : tr(
            "Choose an order, then press Run to resume.",
            "选择新顺序或保留原顺序，再点执行或继续。",
          )
      : f.status === "running"
        ? f.review_id || (f.proposal && !f.approved)
          ? tr(
              "Will pause after this item for review · Esc stops now",
              "本件验收后暂停等确认 · Esc 立即停机",
            )
          : tr(
              "Changes apply after verification · Esc stops now",
              "本件验收后切换顺序 · Esc 立即停机",
            )
        : f.locked
          ? sortRecoveryHint(f) || tr("Reset to start over", "重置场景后可重新开始")
          : f.status === "stopped"
            ? tr("Stopped before gripping. Click Resume to reobserve the next item and continue; verified items are kept.",
              "已停止，尚未夹持物品。点「继续」重新观察下一件并恢复执行，已完成的物品会保留。")
            : tr(
              "Select an item to move it up next. Confirm, then Run.",
              "点物品将它移到下一位，确认顺序后点执行。",
            );
}
function sortEvent(e) {
  if (e.kind === "proposed") {
    const order = e.text.split(" → ");
    message(
      tr("Proposed order", "建议顺序") +
        " · " +
        sortNames(order) +
        tr(". Confirm it in the workspace.", "。请在执行画面中确认。"),
    );
    return;
  }
  if (e.kind === "review_paused") {
    message(
      itemName(e.text) +
        tr(" verified. Paused before the next pick.", "已验收。下一件抓取前已暂停。"),
      "event",
    );
    return;
  }
  const info = {
    settled: tr("Verified", "验收通过"),
    applied: tr("Order applied", "已切换顺序"),
    queued: tr("Queued after verification", "验收后切换"),
    expired: tr("Draft expired", "建议已过期"),
    discarded: tr("Draft discarded", "已撤销建议"),
  };
  if (info[e.kind])
    message(
      info[e.kind] +
        " · " +
        (e.kind === "settled"
          ? itemName(e.text)
          : ["applied", "queued"].includes(e.kind)
            ? sortNames(e.text.split(" → "))
            : e.kind === "discarded"
              ? tr("Original order kept", "已保留原顺序")
              : e.text),
      e.kind === "settled" ? "good" : "event",
    );
}
