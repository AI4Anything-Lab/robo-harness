// Pure command grammar shared by browser recognition, Realtime transcripts and text.
// Only complete, affirmative commands may initiate movement.
function intent(raw, final) {
  // Scene labels are stable for a task. Unknown or reversed combinations never run a default plan.
  let s = raw
    .normalize("NFKC")
    .toLowerCase()
    .replace(/’/g, "'")
    .replace(/[。！？，、.!?,]/g, " ")
    .trim();
  // Reserve local interruption for explicit requests. A negation or a question about
  // a stop is context for the model, not an instruction to stop the arm.
  const words = s.replace(/\s+/g, " ").replace(/([\u3400-\u9fff])\s+(?=[\u3400-\u9fff])/g, "$1");
  const quiet =
    /^(?:请|先|请先|please )?(?:别说了|不要说了|停止播报|停止朗读|停止说话|闭嘴|静音|stop (?:talking|speaking|reading|playback)|be quiet|silence)$/;
  // A constraint on a proposed motion is only safe to interpret while idle.
  // Keep an independent stop clause authoritative even in a preview request.
  const hardStop = /急停|紧急|暂停|停止|停下|立刻停|马上停|立即停|快停|等等|等一下|(?:^|[，。,；;!\s])停(?:[，。,；;!\s]|$)|\b(?:stop|halt|pause|wait)\b/i.test(raw);
  const constraint = /(?:先|暂时)?(?:别|不要|不用|暂不|不许|不)(?:实际|真的|直接|立即|马上)?(?:执行|运行|移动|动|操作)|\b(?:do not|don't|without|no) (?:run|running|execute|executing|execution|move|moving|movement|motion)(?: it)?\b/;
  const previewOnly = !hardStop && constraint.test(words) &&
    /预览|预演|只看(?:看)?(?:路径|计划|动作)|\bpreview\b/i.test(words);
  // Interpret cancellation at clause boundaries, in either verb/object order.
  // Normalization is local to withdrawal and cannot authorize a motion.
  const clauses = raw.normalize("NFKC").toLowerCase().split(/[,。.!;:、\n]+/)
    .map(part => part.trim().replace(/\s+/g, " ")).filter(Boolean);
  const withdrawal = part => part
    .replace(/^(?:(?:please|kindly|now|immediately|right now)\s+|(?:请|麻烦|劳驾|帮我|现在|马上|立即|立刻|先|就|把|将)(?:你)?\s*)+/, "")
    .replace(/(?:\s+(?:please|thanks|thank you|right now|now|immediately)|(?:谢谢(?:你)?|麻烦了|拜托了|好吗|吧|掉|了|一下))+$/, "")
    .trim();
  const cancellation = withdrawal(words);
  // Retention is a no-op only when every clause refers to the same plan.
  // A continuation here never grants permission to run a pending preview.
  // Parse the plan reference separately from the verb and its polarity.
  const owner = "(?:(?:我们|我|你们|你)的?)?";
  const when = "(?:(?:当前|原来|原有|原定|原|这个|刚刚|刚才|此前|之前|这次|正在执行)的?)?";
  const qualifier = "(?:(?:已经|已)?(?:确认|批准|选定|制定|提交|同意|通过|接受)过?的)?";
  const planNoun = owner + when + qualifier + "(?:(?:这|那)(?:个|条|项))?(?:抓取|夹取|拾取|放置|堆叠|移动|分拣)?(?:计划|任务|预览|动作|指令|方案)";
  const cancelVerb = "(?:取消|撤销|撤回|撤掉|撤|作废|终止)";
  const subject = "(?:" + planNoun + "|它|这个|那个)";
  const retention = "(?:保留|保持|维持|留着|留下)";
  const keepChinese = new RegExp("^(?:(?:千万|一定|务必)?(?:不要|不用|不许|不必|别|勿)(?:" +
    cancelVerb + "(?:" + subject + ")?|(?:把|将)?" + subject + cancelVerb + ")|(?:" +
    retention + subject + "|" + subject + "(?:请)?" + retention + ")(?:不变|就好|即可|就行)?)$");
  // Keep the object of a negated withdrawal separate from physical objects.
  // "Drop the task" and "drop the block" must never share a target grammar.
  const operation = "(?:pickup|pick-up|grasp|placement|stacking|transfer)";
  const planType = "(?:plan|task|preview|action|move|command|operation|instructions?)";
  const planRef = "(?:(?:the|this|that|my|our) )?(?:(?:current|original|existing|pending|previous|confirmed|approved|active) )*" +
    "(?:" + planType + "|" + operation + "(?: " + planType + ")?)";
  const reference = "(?:it|them|that|this|" + planRef + ")";
  const negative = "(?:do not|don't|never|no need to|there is no need to|there's no need to)";
  const withdrawalVerb = "(?:cancel|abort|withdraw|revoke|discard|scrap|abandon|drop|call off)";
  const keepEnglish = new RegExp("^(?:" + negative + " " + withdrawalVerb + "(?: (?:" +
    reference + "|anything))?|(?:keep|retain|preserve) " + reference + "(?: unchanged| as is| intact| as planned| as agreed)?|" +
    "leave " + reference + " (?:unchanged|as is|intact|alone)|" +
    "(?:i|we) (?:do not|don't) want " + reference + " (?:to be )?(?:cancelled|canceled|aborted|withdrawn|revoked|discarded))$");
  // A continuation only qualifies a separate retention clause. On its own
  // it must still pass the regular confirmation and resume checks.
  const continueChinese = new RegExp("^(?:还是|仍然|依然|继续)?(?:按|照|按照|依照)" +
    planNoun + "(?:继续)?(?:来|做|执行|进行|操作)?$");
  const continuation = /^(?:继续|(?:and )?(?:keep going|carry on|continue|proceed)(?: as planned| with (?:the |my )?(?:original |current )?plan)?)$/;
  const parts = clauses.map(part => withdrawal(part.replace(/’/g, "'").replace(/([\u3400-\u9fff])\s+(?=[\u3400-\u9fff])/g, "$1")));
  // Accept ordinary pause phrasing without treating polite suffixes as a new goal.
  // Every clause must be a pause, courtesy or explicit plan-retention request.
  const pauseClause = part => /^(?:暂停|停(?:下|止|下来)?|等一下|等等)(?:一下|一会儿?|一会|片刻)?$/.test(part) ||
    /^(?:pause|stop|wait|hold on)(?: for (?:a moment|a bit|a while)| briefly)?$/.test(part);
  const retains = part => keepChinese.test(part) || keepEnglish.test(part);
  if (!/[?？]|吗|是否|能否/.test(raw) && parts.some(pauseClause) &&
      parts.every(part => pauseClause(part) || retains(part) || /^(?:please|thanks|thank you)$/.test(part) || !part))
    return {action:"stop", preview:false};
  if (!hardStop && !/[?？]/.test(raw) && parts.some(retains) &&
      parts.every(part => retains(part) || continueChinese.test(part) || continuation.test(part) || !part))
    return {action:"keep_plan"};
  // The imperative owns the withdrawal. Its object can be a description of
  // ongoing work, so an unfamiliar noun must never downgrade it to a pause.
  const revoke = /取消|撤销|撤掉|撤回|作废|放弃|终止|中止|清除|清空|丢弃/;
  // Resolve the speech act before routing to the model. Strip only leading
  // request scaffolding, never arbitrary text preceding a cancellation verb.
  const conditional = /^(?:if|unless|when|once|provided|suppose|assuming)\b/i.test(words);
  const withdraws = part => {
    const command = withdrawal(part);
    if (!conditional && /^never ?mind$/.test(command)) return true;
    if (!conditional && !/\b(?:not|never|don't|cannot|can't|without|if|unless)\b/.test(command)) {
      const polite = /^(?:can|could|would|will) you\b/.test(command);
      const imperative = command.replace(/^(?:(?:(?:can|could|would|will) you|i (?:want|need) you to|i(?:'d| would) like (?:you )?to|go ahead and|please|kindly|just|now|immediately|right now)\s+)+/, "");
      // Object-sensitive verbs can also describe physical manipulation.
      const retract = /^(?:scratch|forget|disregard|ignore|ditch|drop|retract|strike|shelve)\s+(?:(?:that|it|this)$|(?:(?:the|this|that|my|your|last|previous|current|ongoing|entire|whole)\s+)*(?:task|action|request|instruction|plan|command|operation|job|pickup|order|move)\b)/;
      if ((polite || !command.includes("?")) &&
          (retract.test(imperative.replace(/[?]$/, "")) || /^(?:cancel|discard|abort|withdraw|revoke|discontinue|terminate|abandon|scrap)\b/.test(imperative) ||
           /^call\s+(?:off\b|[^,;!?]+?\s+off\b)/.test(imperative)))
        return true;
    }
    if (/[?？]|吗|是否|怎么|为何|如何|为什么|如果|假如|能否|不|别|勿|没|禁止|无需|(?:进度|状态)$/.test(command))
      return false;
    if (/^clear (?:the |this |that |my )?(?:(?:last|previous|current|pending) )?(?:plan|preview|proposal|instruction)\b/.test(command))
      return true;
    const match = revoke.exec(command);
    return !!match && (match.index === 0 || match.index + match[0].length === command.length);
  };
  const retractRequest = /^(?:let's |let us )?(?:strike|shelve|scrap|discard) (?:this|that|it|my |the )/;
  if (parts.some(part => !conditional && retractRequest.test(part)) || clauses.some(withdraws) || (!/[?？]/.test(raw) && withdraws(cancellation)))
    return {action:"cancel_preview"};
  const pause = (hardStop && /预览|preview|取消|撤销|立刻停|马上停|立即停|快停/i.test(words)) ||
    /^(?:请|帮我|现在|立刻|马上|先|快|赶紧|让机械臂|机械臂|给我)*(?:停(?:下|止)?(?:来|一下|吧|动作|机械臂|分拣|执行|运行|运动)?|暂停|急停|别动|不要动|等一下|等等|取消(?:任务|执行)?)$/.test(
      words,
    ) ||
    /(?:^|[，。？！,.?!]\s*)(?:请|先|立刻|马上|快|赶紧)*(?:停(?:下|止|下来)?|暂停|急停|别动|不要动|等一下|等等|别再动了|不要执行|别执行|取消任务)(?:[，。？！,.?!]|$)/.test(
      raw.trim(),
    ) ||
    /^(?:please )?(?:stop(?! (?:talking|speaking|reading|playback))|wait|cancel|pause|hold on)\b/.test(
      words,
    ) ||
    /(?:^| )(?:急停|紧急停止|别动|立刻停下|emergency stop)(?: |$)/.test(words);
  s = s
    .replace(/\s+/g, " ")
    .replace(/(?:第\s*)?([一二两12])\s*(?:号|个)(?:积木|方块|块)?/g, (_, n) =>
      /[1一]/.test(n) ? "红块" : "绿块",
    )
    .replace(/(?:block|cube|number|target|#)\s*(1|one|2|two)\b/g, (_, n) =>
      /^(1|one)$/.test(n) ? "red" : "green",
    )
    .replace(/([\u3400-\u9fff])\s+(?=[\u3400-\u9fff])/g, "$1");
  const preview = /预览|预演|只看|看看|标一下|指给|标记|换|\b(?:preview|show|mark|switch)\b/.test(s);
  if (quiet.test(words)) return { action: "quiet" };
  if (
    !final &&
    /^(?:please )?stop /.test(words) &&
    ["stop talking", "stop speaking", "stop reading", "stop playback"].some((phrase) =>
      phrase.startsWith(words.replace(/^please /, "")),
    )
  )
    return null;
  if (pause && !previewOnly) {
    // An explicit emergency stop always wins. A completed conditional can
    // only be interpreted with the current motion state in dispatch().
    if (final && /^(?:如果|假如|若|当).+[，,。] *(?:别动|不要动)[。，,] *(?:否则|若否|不然).+/.test(raw.trim()) &&
        !/急停|停下|停止|暂停|紧急|立刻|马上/.test(raw))
      return { action: "stop", preview, conditional: true };
    const rest = raw.trim().replace(/^(?:请|先|立刻|马上|please\s+)*(?:停(?:下来|下|止)?|暂停|急停|等一下|等等|别动|stop|wait|pause|hold on)(?:[，。！？,.!?、：:\s]+|$)/i, "").trim();
    if (final && rest && rest !== raw.trim() && !/^(?:now|please|马上|立刻|先停)[.!。！]*$/i.test(rest))
      return { action: "stop", preview, correction: true };
    return { action: "stop", preview };
  }
  // Parse the whole clause. Never infer a command from isolated verbs or colours.
  // A preview constraint may wrap a command, but cannot be removed from its middle.
  if (previewOnly) {
    const edge = new RegExp("^(?:" + constraint.source + ")|(?:" + constraint.source + ")$");
    s = s.replace(edge, "").trim();
  }
  const question = /[?？]|吗|能否|可不可以/.test(raw);
  // An explicit observation question can use the model, but only for an answer.
  const observation = /只观察|只看|不(?:要)?移动|不动|只回答|只报告|\b(?:without moving|do not move|don't move|observe only|just tell me)\b/.test(words);
  if (observation && /哪|几|多少|距离|远近|位置|颜色|\b(?:which|where|how far|distance|closer|farther|further)\b/.test(words) &&
      !/拿|抓|夹起|放到|叠|改成|改为|预览|执行|取消|撤销|\b(?:pick|grasp|lift|place|put|stack|preview|execute|cancel)\b/.test(words))
    return { action: "inspect" };
  if (question || /^(?:what|why|how|did|does|is|are)\b/.test(words)) return null;
  const prohibited = /不|别|禁止|勿|莫|无需|避免|没|未曾|从未|并非|\b(?:no|not|never|without|avoid|skip|cancel|[a-z]+n't)\b/.test(s.replace(/保持不动$/, "保持"));
  const denial =
    /(?:没(?:有)?|未曾|从未|并非|不是)(?:让|叫|说|要|同意|授权|要求|指示|这个|这条|刚才)|^(?:不对|错了|算了|不要了?$|不是这样)|\b(?:never|did not|didn't|haven't|have not) (?:ask|tell|say|request|authorize|approve)\w*\b|^(?:no$|wrong\b|not (?:this|that)\b)/.test(s);
  const motionOrTarget =
    /拿|抓|拾|夹|放|移|摆|叠|堆|执行|继续|启动|计划|动作|悬停|预览|红|绿|\b(?:pick|picking|grasp|lift|take|stack|put|place|move|hover|run|resume|continue|execute|preview|plan|red|green)\b/.test(s);
  if (denial || (prohibited && motionOrTarget))
    return { action: "clarify", rejectMotion: true };
  if (question || /\d|号|第|#/.test(s) || raw.length > 400) return null;
  s = s.replace(/^(?:请先|请|帮我|麻烦|现在|please )*/, "")
    .replace(/^(?:(?:先|只)?(?:预览|预演)(?:一下)?|只看看?|(?:only )?preview (?:the )?)/, "")
    .replace(/(?:一下|吧)$/, "").trim();
  const asCommand = (action, fields = {}, previewRequired = false) =>
    !final || preview || previewRequired
      ? { action: "preview", ...fields, goal: action, ...(previewOnly ? {previewOnly} : {}) }
      : { action, ...fields };
  const color = word => /红|red/.test(word) ? "red" : "green";
  // Reduce only complete object names, preserving order for asymmetric relations.
  s = s.replace(/([红绿])(?:色)?(?:方块|积木|块)?/g, "$1")
    .replace(/\b(?:the )?(red|green)(?: (?:block|cube))?\b/g, "$1");
  const transfer = s.match(/^(?:把|将)?([红绿])(?:堆叠|叠|放|移|摆)(?:到|在|至)?([红绿])上(?:面)?$/) ||
    s.match(/^(?:stack|put|place|move) (red|green) (?:on|onto|on top of) (red|green)$/) ||
    (preview && s.match(/^(?:(?:putting|placing) )?(red|green) (?:on|onto|on top of) (red|green)$/));
  if (transfer) {
    const object = color(transfer[1]);
    const support = color(transfer[2]);
    if (object === support) return null;
    if (object === "red" && /叠|stack/.test(s)) return asCommand("stack");
    return asCommand("place_on", { object, support });
  }
  const pick = s.match(/^(?:(?:拿起|拿住|抓起|拾起|夹起|抓住)([红绿])|(?:把|将)([红绿])(?:拿起|抓起|拾起|夹起|拿住|抓住)(?:来)?)(?:(?:并|然后)?保持(?:夹持|不动|住)?)?$/) ||
    s.match(/^(?:pick up|grasp|lift|take) (red|green)(?: and hold(?: it)?)?$/) ||
    s.match(/^pick (red|green) up$/) ||
    (preview && s.match(/^(?:picking up|grasping|lifting) (red|green)$/));
  if (pick) return asCommand("pick", {object: color(pick[1] || pick[2])});
  if (/^(?:堆叠|叠起来|stack|stack red)$/.test(s)) return asCommand("stack");
  if (/^(?:(?:把|将)?红?放(?:到|在)?[这那]里?|(?:put|place) (?:it |red )?here)$/.test(s))
    return asCommand("place", /红|red/.test(s) ? {object:"red"} : {});
  const hover = s.match(/^(?:悬停在?|移到)([红绿])(?:上方|上面|上)?(?:悬停)?$/) ||
    s.match(/^hover (?:(?:over|above) )?(red|green)$/);
  if (hover) return asCommand("hover", {target:color(hover[1])});
  if (preview && /^(?:换成|标一下|看看|标记|(?:show|mark|switch to) )?(?:红|绿|red|green)$/.test(s))
    return asCommand("hover", {target:color(s)}, true);
  if (previewOnly) return {action:"clarify"};
  if (final && !preview && /^(?:继续|执行|开始|恢复|运行|go|run|resume|continue)$/.test(s))
    return { action: "resume" };
  if (final && /^(?:检查|验收|验证|verify|check)$/.test(s)) return { action: "verify" };
  return null;
}

function makeVoice({ getFrame, send, dispatch, say, tr, element, onState = () => {} }) {
  const $ = element;
  let recognition,
    nativeTurn,
    session,
    sessionNumber = 0,
    localSpeech,
    rtc,
    generation = 0,
    read = false;
  const note = (text, source = "playback") => send("note", { text: text.slice(0, 400), source });
  const active = (id, on) => {
    $(id).setAttribute("aria-pressed", String(on));
    if (id !== "talk") onState(on ? id : null);
  };

  function silence() {
    if (localSpeech) {
      note("cut · " + localSpeech.offset + " chars · " + localSpeech.text);
      localSpeech = null;
      speechSynthesis.cancel();
    }
    rtc?.silence();
  }
  function speak(text) {
    if (
      (!read && !session?.aloud) ||
      rtc ||
      !window.speechSynthesis ||
      (session?.continuous && nativeTurn)
    )
      return;
    silence();
    const line = new SpeechSynthesisUtterance(text);
    localSpeech = line;
    line.lang = document.documentElement.lang;
    line.offset = 0;
    line.onstart = () => {
      if (line === localSpeech) note("play · " + text);
    };
    line.onboundary = (e) => {
      line.offset = e.charIndex;
    };
    line.onerror = () => {
      if (line === localSpeech) localSpeech = null;
    };
    line.onend = () => {
      if (line === localSpeech) {
        note("end · " + text);
        localSpeech = null;
      }
    };
    speechSynthesis.speak(line);
  }
  function cutReply() {
    generation++;
    silence();
    if (typeof cancelAstra === "function") cancelAstra(false);
  }
  // Manual takeover closes the mic. A speech onset cuts only the old reply.
  function interrupt() {
    cancelNative();
    cutReply();
  }
  function confirmRun() {
    if (!session?.continuous) return interrupt();
    nativeTurn = null;
    cutReply();
    onState("waiting");
  }
  function hear(turn, text, final, source) {
    if (turn.id !== generation || turn.closed) return;
    // An interim "stop" is also the beginning of "stop talking". Wait for
    // the recognizer to disambiguate it. Never let a contradictory late
    // execution command supersede a pending stop in the same utterance.
    if (
      turn.stopPrefix &&
      final &&
      (!text || ["stack", "place", "hover", "resume", "place_on", "pick"].includes(intent(text, true)?.action))
    ) {
      text = turn.stopPrefix;
    }
    if (!text) {
      if (final) dispatch(null, "", source, true);
      return;
    }
    let cmd = intent(text, final);
    if ((cmd?.previewOnly || cmd?.action === "cancel_preview") && getFrame()?.status === "running")
      cmd = { action: "stop", correction: true, withdraw: true };
    const fragment = text
      .normalize("NFKC")
      .toLowerCase()
      .replace(/[\s.!?,。]+/g, "");
    if (
      !final &&
      cmd?.action === "stop" &&
      /^(?:(?:请|先|请先)?停(?:止)?|(?:please)?stop)$/.test(fragment)
    ) {
      turn.stopPrefix = text;
      say(text);
      dispatch(null, "", source, true);
      return;
    }
    // Keep the conflict guard for the full turn, even if the recognizer
    // rewrites a partial into "run" before confirming it as the final text.
    // A complete silence request or a question still follows its own intent.
    // The system's echo cancellation can leave fragments of a long spoken reply.
    if (turn.playback && cmd?.action !== "stop") {
      const normalize = (line) => line.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
      const fragment = normalize(text);
      if (fragment.length >= 6 && normalize(turn.playback).includes(fragment)) {
        dispatch(null, "", source, true);
        return;
      }
    }
    say(text);
    if (final && (cmd?.action === "quiet" || (!cmd && $("model").value !== "astra")))
      note(text, source);
    if (final && cmd?.action === "quiet") {
      dispatch(null, "", source, true);
      silence();
      turn.closed = true;
      return;
    }
    if (cmd?.action === "stop") {
      turn.closed = true;
      interrupt();
      dispatch(cmd, text, source);
      return;
    }
    if (!final) {
      // Preview the provisional target on the current frame without changing the server plan.
      dispatch(cmd?.action === "preview" ? cmd : null, text, source, true);
      return;
    }
    turn.closed = true;
    turn.handled = dispatch(cmd, text, source, false, !!turn.continuous);
  }
  const native = typeof window !== "undefined" && window.webkit?.messageHandlers?.dictation;
  function releaseNative() {
    const button = session.continuous ? "continuous" : "dictate";
    session = nativeTurn = null;
    active(button, false);
    active("talk", read);
  }
  function cancelNative() {
    if (!session) return;
    native.postMessage({ action: "cancel", id: session.id });
    releaseNative();
  }
  function startNative(continuous) {
    disconnect();
    stopBrowser();
    interrupt();
    session = { id: String(++sessionNumber), continuous, sequence: 0, aloud: continuous };
    if (!continuous) nativeTurn = { id: generation };
    active(continuous ? "continuous" : "dictate", true);
    active("talk", read || continuous);
    native.postMessage({
      action: "start",
      id: session.id,
      lang: document.documentElement.lang,
      mode: continuous ? "continuous" : "single",
    });
  }
  if (native) {
    $("dictate").hidden = $("continuousControls").hidden = false;
    $("dictate").onclick = () => {
      if (session && !session.continuous) native.postMessage({ action: "end", id: session.id });
      else startNative(false);
    };
    $("continuous").onclick = () => {
      if (session?.continuous) return interrupt();
      if ($("model").value === "realtime") {
        say(
          tr(
            "Select Local or Astra for on-device conversation.",
            "请选择本地助手或 Astra 开启连续对话。",
          ),
        );
        return;
      }
      startNative(true);
      $("preferences").close?.();
    };
    window.roboDictation = (id, state, text = "", sequence = 0) => {
      if (!session || session.id !== id) return;
      const { continuous } = session;
      if (state === "speech" && continuous) {
        if (!Number.isSafeInteger(sequence) || sequence <= session.sequence) return;
        session.sequence = sequence;
        const playback = localSpeech?.text;
        cutReply();
        nativeTurn = { id: generation, continuous, playback };
        dispatch(null, "", "voice", true);
        return onState("hearing");
      }
      if (sequence !== session.sequence) return;
      if (state === "listening") return onState(continuous ? "waiting" : "listening");
      const current = nativeTurn;
      if (["finishing", "pause", "partial", "final"].includes(state) && !current) return;
      if (state === "finishing") return onState(continuous ? "transcribing" : "finishing");
      if (state === "pause") return onState("pause");
      if (state === "partial") {
        if (continuous) onState("hearing");
        return hear(current, text.trim(), false, "voice");
      }
      if (continuous && state === "final") {
        nativeTurn = null;
        onState("waiting");
        hear(current, text.trim(), true, "voice");
        return;
      }
      releaseNative();
      if (state === "final" && (text.trim() || current?.stopPrefix))
        hear(current, text.trim(), true, "voice");
      else if (state === "idle")
        say(tr("Mic closed after two minutes of inactivity.", "两分钟没有说话，麦克风已关闭。"));
      else if (state === "audio")
        say(
          tr("Check the audio device or try single dictation.", "请检查音频设备，或尝试单句听写。"),
        );
      else if (state === "denied")
        say(
          tr(
            "Allow microphone and speech recognition in System Settings.",
            "请在系统设置中允许麦克风与语音识别。",
          ),
        );
      else if (state !== "cancel")
        say(
          tr(
            "No result. Check on-device dictation for this language.",
            "没有识别结果，请检查当前语言的本机听写是否可用。",
          ),
        );
    };
  }
  function stopBrowser() {
    const old = recognition;
    recognition = null;
    old?.abort();
    active("mic", false);
  }
  function startBrowser() {
    const API = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!API) return say(tr("Browser recognition unavailable", "浏览器不支持语音识别"));
    const r = (recognition = new API());
    let turn;
    r.continuous = true;
    r.interimResults = true;
    r.lang = document.documentElement.lang;
    r.onspeechstart = () => {
      if (r !== recognition) return;
      silence();
      turn = { id: generation };
    };
    r.onresult = (e) => {
      if (r !== recognition) return;
      for (let n = e.resultIndex; n < e.results.length; n++) {
        const result = e.results[n];
        turn ??= { id: generation };
        hear(turn, result[0].transcript.trim(), result.isFinal, "voice");
        if (result.isFinal) turn = null;
      }
    };
    r.onerror = (e) => {
      if (r !== recognition || e.error === "no-speech") return;
      stopBrowser();
      say(tr("Mic unavailable · ", "无法收音 · ") + e.error);
    };
    r.onend = () => {
      if (r !== recognition) return;
      turn = null;
      setTimeout(() => {
        if (r === recognition) start();
      }, 250);
    };
    function start() {
      try {
        r.start();
        active("mic", true);
      } catch {
        stopBrowser();
        say(tr("Mic unavailable", "无法收音"));
      }
    }
    start();
  }
  function disconnect() {
    const old = rtc;
    rtc = null;
    old?.close();
    if (old) $("rtcStatus").textContent = tr("Disconnected", "已断开");
    active("rtc", false);
  }
  function rtcState(text) {
    $("rtcStatus").textContent = text;
    say(text);
  }
  async function connect() {
    const secret = $("key").value.trim();
    $("key").value = "";
    if (!/^ek_[a-zA-Z0-9_-]+$/.test(secret)) {
      rtcState(tr("Enter a temporary ek_ client secret", "请输入 ek_ 开头的临时令牌"));
      return;
    }
    cancelNative();
    stopBrowser();
    silence();
    if (typeof RTCPeerConnection === "undefined" || !navigator.mediaDevices)
      return rtcState(tr("WebRTC or microphone unavailable", "当前环境不支持 WebRTC 或麦克风"));
    const began = Date.now();
    rtcState(tr("Connecting · mic", "连接中 · 麦克风"));
    const peer = new RTCPeerConnection(),
      speaker = new Audio(),
      dc = peer.createDataChannel("oai-events");
    let stream,
      ready = false,
      last = -Infinity,
      turn,
      response,
      playing = false,
      sequence = 0,
      pendingReply = null,
      lastImage = null,
      lastState = null;
    speaker.muted = true;
    const abort = new AbortController();
    const emit = (data) => {
      if (dc.readyState === "open") dc.send(JSON.stringify(data));
    };
    function observe(frame, force = false) {
      if (!ready || !frame || dc.readyState !== "open" || dc.bufferedAmount > 128000) return;
      const state = JSON.stringify({
        goal: frame.goal,
        order: frame.order,
        done: frame.done,
        active: frame.item,
        plan: frame.plan_id,
        phase_id: frame.phase_id,
        selected: frame.selected,
        point: frame.point,
        phase: frame.phase,
        status: frame.status,
        checks: frame.checks?.status,
        visible: ["red", "green"].filter((c) => frame.overlay?.[c]),
      });
      const changed = state !== lastState;
      const fresh = frame.image && frame.image !== lastImage;
      if (!changed && !fresh) return;
      if (!force && !changed && frame.time - last < 1) return;
      const content = [
        { type: "input_text", text: "Simulator observation F" + frame.frame + " · " + state },
      ];
      if (fresh && (force || frame.time - last >= 1 || frame.status !== "running")) {
        content.push({ type: "input_image", image_url: "data:image/jpeg;base64," + frame.image });
        lastImage = frame.image;
        last = frame.time;
      }
      lastState = state;
      emit({ type: "conversation.item.create", item: { type: "message", role: "user", content } });
    }
    // Correlate creation as well as completion. A cancelled response may be created
    // after the next request. Never unmute it, even during another turn.
    function requestReply() {
      pendingReply = String(++sequence);
      emit({ type: "response.create", response: { metadata: { robo_turn: pendingReply } } });
    }
    function owns(id) {
      return !!id && id === response?.id;
    }
    const channel = (rtc = {
      observe,
      ask(text) {
        if (!ready) return false;
        observe(getFrame(), true);
        emit({
          type: "conversation.item.create",
          item: { type: "message", role: "user", content: [{ type: "input_text", text }] },
        });
        requestReply();
        return true;
      },
      silence() {
        pendingReply = null;
        speaker.muted = true;
        if (response && !response.done) emit({ type: "response.cancel", response_id: response.id });
        if (ready) emit({ type: "output_audio_buffer.clear" });
        if (playing) note("cut · Realtime");
        playing = false;
        response = null;
      },
      close() {
        window.clearTimeout?.(deadline);
        abort.abort();
        stream?.getTracks().forEach((t) => t.stop());
        speaker.pause();
        speaker.srcObject = null;
        dc.close();
        peer.close();
      },
    });
    function fail(reason) {
      if (channel !== rtc) return;
      disconnect();
      rtcState(
        typeof reason === "string"
          ? reason
          : tr("Realtime disconnected · check network", "实时语音断开，请检查网络"),
      );
    }
    const deadline = window.setTimeout?.(() => fail(tr("Connection timed out", "连接超时")), 30000);
    active("rtc", true);
    peer.onconnectionstatechange = () => {
      if (["failed", "disconnected"].includes(peer.connectionState)) fail();
    };
    peer.ontrack = (e) => {
      if (channel !== rtc) return;
      speaker.srcObject = e.streams[0] || new MediaStream([e.track]);
      speaker.play().catch(() => say(tr("Allow audio playback", "请允许播放声音")));
    };
    dc.onclose = fail;
    dc.onopen = () =>
      emit({
        type: "session.update",
        session: {
          type: "realtime",
          instructions:
            "You are the observer for a simulated Panda. Answer the user's spoken question in their language in one sentence. Describe only the latest simulator observation. Never issue commands. Only report success if the corresponding simulator check passed. Do not respond to observations alone.",
          audio: {
            input: {
              transcription: { model: "gpt-4o-mini-transcribe" },
              turn_detection: {
                type: "server_vad",
                create_response: false,
                interrupt_response: true,
              },
            },
          },
        },
      });
    dc.onmessage = (e) => {
      if (channel !== rtc) return;
      const m = JSON.parse(e.data);
      switch (m.type) {
        case "session.updated":
          window.clearTimeout?.(deadline);
          ready = true;
          observe(getFrame(), true);
          rtcState(
            tr("Connected · mic, frames & state", "已连接 · 麦克风、画面与状态") +
              " · " +
              (Date.now() - began) +
              " ms",
          );
          break;
        case "input_audio_buffer.speech_started":
          interrupt();
          turn = { id: generation, item: m.item_id, text: "" };
          observe(getFrame(), true);
          break;
        case "conversation.item.input_audio_transcription.delta":
          if (turn?.item === m.item_id) hear(turn, (turn.text += m.delta), false, "realtime");
          break;
        case "conversation.item.input_audio_transcription.completed":
          if (turn?.item !== m.item_id || turn.id !== generation || turn.closed) break;
          if (!m.transcript?.trim()) {
            turn.closed = true;
            dispatch(null, "", "realtime", true);
            break;
          }
          hear(turn, m.transcript, true, "realtime");
          // A local movement command already has an authoritative acknowledgement.
          // Only questions need a model reply.
          if (turn.id === generation && !turn.handled && !intent(m.transcript, true)) {
            observe(getFrame(), true);
            requestReply();
          }
          break;
        case "response.created": {
          const tag = m.response.metadata?.robo_turn;
          if (!pendingReply || tag !== pendingReply) {
            if (!owns(m.response.id)) emit({ type: "response.cancel", response_id: m.response.id });
            break;
          }
          response = { id: m.response.id, done: false, reported: false };
          pendingReply = null;
          break;
        }
        case "response.done":
          if (!owns(m.response.id)) break;
          response.done = true;
          if ((!playing && response.audioStarted) || m.response.status !== "completed") {
            speaker.muted = true;
            response = null;
            playing = false;
          }
          break;
        case "output_audio_buffer.started":
          if (!owns(m.response_id) || playing || response.audioStarted) break;
          response.audioStarted = true;
          speaker.muted = false;
          playing = true;
          note("play · Realtime");
          break;
        case "output_audio_buffer.cleared":
        case "output_audio_buffer.stopped":
          if (!owns(m.response_id) || !playing) break;
          playing = false;
          speaker.muted = true;
          note("end · Realtime");
          if (response.done) response = null;
          break;
        case "response.output_audio_transcript.done":
          if (owns(m.response_id) && !response.done && !response.reported && m.transcript) {
            response.reported = true;
            note(m.transcript, "system");
          }
          break;
        case "conversation.item.input_audio_transcription.failed":
          if (m.item_id !== turn?.item || turn.id !== generation) break;
          turn.closed = true;
          dispatch(null, "", "realtime", true);
          say(tr("Transcription failed", "转写失败"));
          break;
        case "error":
          if (!ready) fail();
          else if (m.error?.code !== "response_cancel_not_active")
            say(tr("Realtime event error", "实时语音事件异常"));
          break;
      }
    };
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true },
        video: false,
      });
      if (channel !== rtc) {
        channel.close();
        return;
      }
      for (const track of stream.getAudioTracks()) peer.addTrack(track, stream);
      const offer = await peer.createOffer();
      await peer.setLocalDescription(offer);
      const answer = await fetch("https://api.openai.com/v1/realtime/calls", {
        method: "POST",
        body: offer.sdp,
        signal: abort.signal,
        redirect: "error",
        headers: { Authorization: "Bearer " + secret, "Content-Type": "application/sdp" },
      });
      if (!answer.ok)
        return fail(
          failure({
            status: answer.status,
            code: [401, 403].includes(answer.status)
              ? "auth"
              : answer.status === 429
                ? "limit"
                : answer.status >= 500
                  ? "upstream"
                  : "request",
          }),
        );
      await peer.setRemoteDescription({ type: "answer", sdp: await answer.text() });
    } catch (err) {
      fail(
        err.name === "NotAllowedError"
          ? tr("Microphone permission denied", "麦克风访问被拒绝")
          : err.name === "NotFoundError"
            ? tr("No microphone", "未找到麦克风")
            : null,
      );
    }
  }
  $("mic").onclick = () => {
    cancelNative();
    if (recognition) stopBrowser();
    else {
      disconnect();
      startBrowser();
    }
  };
  $("talk").onclick = () => {
    const enabled = !(read || session?.aloud);
    if (session?.continuous) session.aloud = false;
    read = enabled;
    active("talk", enabled);
    if (!enabled) silence();
    else speak(tr("Listening controls are available.", "语音播报已开启。"));
  };
  $("quiet").onclick = silence;
  $("rtc").onclick = () => (rtc ? disconnect() : connect());
  return {
    interrupt,
    confirmRun,
    speak,
    silence,
    observe: (frame) => rtc?.observe(frame),
    ask: (text) => rtc?.ask(text) || false,
    close() {
      interrupt();
      stopBrowser();
      disconnect();
    },
  };
}
