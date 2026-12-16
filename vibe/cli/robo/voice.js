// Pure command grammar shared by browser recognition, Realtime transcripts and text.
// Only complete, affirmative commands may initiate movement.
function intent(raw, final) {
  // Scene labels are stable for a task. Unknown or reversed combinations never run a default plan.
  let s = raw
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[。！？，、.!?,]/g, " ")
    .trim();
  const quiet = /别说了|停止播报|闭嘴|静音|stop (talking|speaking)|be quiet|silence/;
  const rest = s.replace(quiet, "");
  const pause =
    /(?<!悬)停|等一下|等等|先别|不要|别动|取消|暂停|不(?:要|用|许|能|想|执行|抓|叠)|别|\b(stop|wait|cancel|pause|hold on|no|not|never|don['’]?t)\b/.test(
      rest,
    );
  s = s
    .replace(/\s+/g, " ")
    .replace(/(?:第\s*)?([一二两12])\s*(?:号|个)(?:积木|方块|块)?/g, (_, n) =>
      /[1一]/.test(n) ? "红块" : "绿块",
    )
    .replace(/(?:block|cube|number|target|#)\s*(1|one|2|two)\b/g, (_, n) =>
      /^(1|one)$/.test(n) ? "red" : "green",
    )
    .replace(/([\u3400-\u9fff])\s+(?=[\u3400-\u9fff])/g, "$1");
  const preview = /预览|看看|标一下|指给|标记|在哪|换|preview|show|mark|switch/.test(s);
  if (pause) return { action: "stop", preview };
  if (quiet.test(s)) return { action: "quiet" };
  if (/\d|号|第|#/.test(s) || /绿.*红|green.*red/.test(s)) return null;
  const color = /绿|green/.test(s) ? "green" : /红|red/.test(s) ? "red" : null;
  const stack = /堆|叠|红.*(?:放|到).*绿|\bstack\b|red.*on.*green/.test(s);
  const place = /放这|放到这|放在这|放那|(?:put|place).*here/.test(s);
  const hover = /悬停|移到|hover/.test(s);
  const goal = stack ? "stack" : place ? "place" : color || hover ? "hover" : null;
  if (
    !final ||
    preview ||
    /[?？]|吗|能否|可不可以|^(can|could|would|what|where)\b/.test(raw.toLowerCase())
  ) {
    return goal || preview ? { action: "preview", goal, target: color } : null;
  }
  if (/^((请|帮我|现在|please )?(继续|执行|开始|恢复|运行|go|run|resume|continue))$/.test(s))
    return { action: "resume" };
  if (/检查|验收|验证|verify|check/.test(s)) return { action: "verify" };
  const zhStack =
    /^(?:请|帮我|现在|开始|执行|把|将)*(?:堆叠|叠起来|红(?:色)?(?:方块|积木|块)?(?:堆叠|叠|放)(?:到|在)?绿(?:色)?(?:方块|积木|块)?(?:上面|上)?)$/;
  const enStack =
    /^(?:please )?(?:stack(?: (?:the )?red(?: (?:block|cube))?(?: (?:on|onto) (?:the )?green(?: (?:block|cube))?)?)?|put red on green)$/;
  if (stack && (zhStack.test(s) || enStack.test(s))) return { action: "stack" };
  if (
    place &&
    /^(?:(?:请|帮我|把|将)*(?:红(?:色)?(?:方块|积木|块)?)?放(?:到|在)?[这那]里?|(?:please )?(?:put|place) (?:it |(?:the )?red (?:(?:cube|block) )?)?here)$/.test(
      s,
    )
  )
    return { action: "place" };
  if (
    hover &&
    color &&
    /^(?:(?:请|帮我|现在)*(?:悬停在?|移到)[红绿](?:色)?(?:方块|积木|块)?(?:上方|上面|上)?(?:悬停)?|(?:please )?hover (?:(?:over|above) )?(?:the )?(?:red|green)(?: (?:block|cube))?)$/.test(
      s,
    )
  )
    return { action: "hover", target: color };
  return color ? { action: "preview", target: color, goal: "hover" } : null;
}

function makeVoice({ getFrame, send, dispatch, say, tr, element, onState = () => {} }) {
  const $ = element;
  let recognition,
    nativeTurn,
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
    if (!read || rtc || !window.speechSynthesis) return;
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
    line.onend = () => {
      if (line === localSpeech) {
        note("end · " + text);
        localSpeech = null;
      }
    };
    speechSynthesis.speak(line);
  }
  // A later gesture or stop invalidates already captured speech, even before its final arrives.
  function interrupt() {
    generation++;
    cancelNative();
    if (typeof cancelAstra === "function") cancelAstra(false);
    silence();
  }
  function hear(turn, text, final, source) {
    if (turn.id !== generation || turn.closed) return;
    if (!text) {
      if (final) dispatch(null, "", source, true);
      return;
    }
    const cmd = intent(text, final);
    say(text);
    if (final && (cmd?.action === "quiet" || (!cmd && $("model").value !== "astra")))
      note(text, source);
    if (cmd?.action === "quiet") {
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
    turn.handled = dispatch(cmd, text, source, false);
  }
  const native = typeof window !== "undefined" && window.webkit?.messageHandlers?.dictation;
  function cancelNative() {
    if (!nativeTurn) return;
    native.postMessage({ action: "cancel", id: String(nativeTurn.id) });
    nativeTurn = null;
    active("dictate", false);
  }
  if (native) {
    $("dictate").hidden = false;
    $("dictate").onclick = () => {
      if (nativeTurn) {
        native.postMessage({ action: "end", id: String(nativeTurn.id) });
        return;
      }
      disconnect();
      stopBrowser();
      interrupt();
      nativeTurn = { id: generation };
      active("dictate", true);
      native.postMessage({
        action: "start",
        id: String(generation),
        lang: document.documentElement.lang,
      });
    };
    window.roboDictation = (id, state, text) => {
      const current = nativeTurn;
      if (!current || String(current.id) !== id || current.id !== generation) return;
      if (state === "listening" || state === "finishing") return onState(state);
      if (state === "partial") return hear(current, text, false, "voice");
      nativeTurn = null;
      active("dictate", false);
      if (state === "final" && text.trim()) hear(current, text, true, "voice");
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
    read = !read;
    active("talk", read);
    if (!read) silence();
    else speak(tr("Listening controls are available.", "语音播报已开启。"));
  };
  $("quiet").onclick = silence;
  $("rtc").onclick = () => (rtc ? disconnect() : connect());
  return {
    interrupt,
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
