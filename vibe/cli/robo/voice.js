// Pure command grammar shared by browser recognition, Realtime transcripts and text.
// Only complete, affirmative commands may initiate movement.
function intent(raw, final) {
  const s = raw
    .toLowerCase()
    .replace(/[。！？，、.!?,]/g, " ")
    .trim();
  const quiet = /别说了|停止播报|闭嘴|静音|stop (talking|speaking)|be quiet|silence/;
  const rest = s.replace(quiet, "");
  const pause =
    /(?<!悬)停|等一下|等等|先别|不要|别动|取消|暂停|不(?:要|用|许|能|想|执行|抓|叠)|别|\b(stop|wait|cancel|pause|hold on|no|not|never|don['’]?t)\b/.test(
      rest,
    );
  const preview = /预览|看看|标一下|指给|标记|在哪|换|preview|show|mark|switch/.test(s);
  if (pause) return { action: "stop", preview };
  if (quiet.test(s)) return { action: "quiet" };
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
  if (/绿.*(?:到|在|放).*红|green.*on.*red/.test(s)) return null;
  const zhStack =
    /^(?:请|帮我|现在|开始|执行|把|将)*(?:堆叠|叠起来|红(?:色)?(?:方块|积木|块)?(?:堆叠|叠|放)(?:到|在)?绿(?:色)?(?:方块|积木|块)?(?:上面|上)?)$/;
  const enStack =
    /^(?:please )?(?:stack(?: (?:the )?red(?: (?:block|cube))?(?: (?:on|onto) (?:the )?green(?: (?:block|cube))?)?)?|put red on green)$/;
  if (stack && (zhStack.test(s) || enStack.test(s))) return { action: "stack" };
  if (place && /^(?:请|帮我|把|将|红|放|put|place)/.test(s)) return { action: "place" };
  if (hover && /^(?:请|帮我|悬停|移到|hover|please hover)/.test(s))
    return { action: "hover", target: color };
  return color ? { action: "preview", target: color, goal: "hover" } : null;
}

function makeVoice({ getFrame, send, dispatch, say, tr, element }) {
  const $ = element;
  let recognition,
    localSpeech,
    rtc,
    generation = 0,
    read = false;
  const note = (text, source = "playback") => send("note", { text: text.slice(0, 400), source });
  const active = (id, on) => $(id).setAttribute("aria-pressed", String(on));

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
    silence();
  }
  function hear(turn, text, final, source) {
    if (!text || turn.id !== generation || turn.closed) return;
    const cmd = intent(text, final);
    say(text);
    if (final) note(text, source);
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
      if (cmd?.action === "preview") {
        dispatch(cmd, text, source, true);
      }
      return;
    }
    turn.closed = true;
    dispatch(cmd, text, source, false);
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
    active("rtc", false);
  }
  async function connect() {
    const secret = $("key").value.trim();
    $("key").value = "";
    if (!/^ek_[a-zA-Z0-9_-]+$/.test(secret)) {
      say(tr("Enter a temporary ek_ client secret", "请输入 ek_ 开头的临时令牌"));
      return;
    }
    stopBrowser();
    silence();
    const peer = new RTCPeerConnection(),
      speaker = new Audio(),
      dc = peer.createDataChannel("oai-events");
    let stream,
      ready = false,
      last = -Infinity,
      turn,
      response,
      playing = false,
      suppress = false;
    const abort = new AbortController();
    const emit = (data) => {
      if (dc.readyState === "open") dc.send(JSON.stringify(data));
    };
    function observe(frame, force = false) {
      if (!ready || !frame || dc.bufferedAmount > 128000 || (!force && frame.time - last < 1)) return;
      last = frame.time;
      const state = JSON.stringify({
        frame: frame.frame,
        goal: frame.goal,
        selected: frame.selected,
        point: frame.point,
        phase: frame.phase,
        status: frame.status,
        checks: frame.checks.status,
      });
      emit({
        type: "conversation.item.create",
        item: {
          type: "message",
          role: "user",
          content: [
            { type: "input_text", text: "Simulator observation · " + state },
            { type: "input_image", image_url: "data:image/jpeg;base64," + frame.image },
          ],
        },
      });
    }
    const channel = (rtc = {
      observe,
      ask(text) {
        if (!ready) return false;
        observe(getFrame(), true);
        suppress=false;
        emit({ type:"conversation.item.create", item:{type:"message",role:"user",content:[{type:"input_text",text}]} });
        emit({type:"response.create"});
        return true;
      },
      silence() {
        suppress = true;
        speaker.muted = true;
        if (response) emit({ type: "response.cancel", response_id: response });
        if (ready) emit({ type: "output_audio_buffer.clear" });
        if (playing) note("cut · Realtime");
        playing = false;
        response = null;
      },
      close() {
        abort.abort();
        stream?.getTracks().forEach((t) => t.stop());
        speaker.pause();
        speaker.srcObject = null;
        dc.close();
        peer.close();
      },
    });
    function fail() {
      if (channel !== rtc) return;
      disconnect();
      say(
        tr(
          "Realtime disconnected · check credentials or mic",
          "实时连接已断开，请检查临时令牌或麦克风",
        ),
      );
    }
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
          ready = true;
          observe(getFrame(), true);
          say(tr("Realtime connected", "实时语音已连接"));
          break;
        case "input_audio_buffer.speech_started":
          silence();
          turn = { id: generation, item: m.item_id, text: "" };
          observe(getFrame(), true);
          break;
        case "conversation.item.input_audio_transcription.delta":
          if (turn?.item === m.item_id) hear(turn, (turn.text += m.delta), false, "realtime");
          break;
        case "conversation.item.input_audio_transcription.completed":
          if (turn?.item !== m.item_id || turn.id !== generation || turn.closed) break;
          hear(turn, m.transcript, true, "realtime");
          if (turn.id === generation && intent(m.transcript, true)?.action !== "quiet") {
            suppress = false;
            observe(getFrame(), true);
            emit({ type: "response.create" });
          }
          break;
        case "response.created":
          response = m.response.id;
          if (suppress) channel.silence();
          else speaker.muted = false;
          break;
        case "response.done":
          if (m.response.id === response) response = null;
          break;
        case "output_audio_buffer.started":
          playing = true;
          note("play · Realtime");
          break;
        case "output_audio_buffer.stopped":
          playing = false;
          note("end · Realtime");
          break;
        case "response.output_audio_transcript.done":
          if (!suppress) note(m.transcript, "system");
          break;
        case "conversation.item.input_audio_transcription.failed":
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
      if (!answer.ok) throw new Error();
      await peer.setRemoteDescription({ type: "answer", sdp: await answer.text() });
    } catch {
      fail();
    }
  }
  $("mic").onclick = () => {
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
