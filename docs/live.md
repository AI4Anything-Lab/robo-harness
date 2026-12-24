# Robo Live

Run `./robo live --open` from the checkout with [uv installed](getting-started.md).
A single local tab controls a MuJoCo Panda in the Stack scene. Text, pointer and
simulation work without an API key. Open **Settings** to switch languages.

Start in the chat box. Ask “status” to see the current state. Choose
**Preview a stack** to open the workspace, or use **Workspace** in the
toolbar to see the robot before sending anything. Hiding the workspace
keeps the simulation running. **Stop** and **Esc** still interrupt it.

1. Choose **Preview a stack** to inspect the approach, lift and release path.
   No motion is dispatched. The white marker follows the gripper. Click the
   zoom control to see the wider camera view.
2. Give an object-level command such as **“Pick up block 1 and hold”** or
   **“Place block 2 on block 1.”** The preview identifies the moved object and,
   for stacking, its support. **Run** executes the displayed plan. A successful
   pick remains held so the next placement instruction can continue from that
   measured state. Click **1** or **2** to preview a hover. Choose **Top** and
   click a clear spot inside the dashed area to mark a table destination for the
   currently held object, or red when nothing is held.
3. During motion, press **Esc**, click the camera image or say “stop”. Look for
   **STOP ACK** and the control cycle. After the stop, select a new target or
   resume. The controller takes a fresh observation. If a grasp is uncertain,
   Robo locks further motion until you reset. Close the session if the stop is
   unconfirmed.
4. **Check stack** tests whether the red block is released and rests on green
   for at least 20 consecutive stable simulation cycles. The result comes from the
   simulator. Hover and placement have their own end-position checks.
5. Open **Compare before & after** in a motion card. Select a step to see its
   two observed frames and, for movement, the final gripper error. Expand
   **Motion commands** to inspect or copy the simulation commands and
   receipts as JSON.
6. Close the tab and open the printed `replay.html`. Scrub the camera, inputs,
   speech events, commands, receipts and verdict on one timeline. In replay,
   click a comparison image to seek to that frame.

For a dry run, ask “Preview red on green, do not execute.” To clear the
proposal before running, say “Cancel the plan.” This also invalidates its
pending confirmation. Ask for a new preview to continue. During motion,
use **Stop** or **Esc** to pause immediately. Resume only after a confirmed stop
and a fresh observation. “Cancel the task” or a correction such as “Stop, pick
up green instead” also withdraws the old goal. In local mode, request and
confirm a fresh preview before moving again.

输入「只预览把红块叠到绿块上，先不要执行」查看路径。确认之前可以说「撤销当前预览」。
运行中说「停」可以暂停，确认停机并重新观测后可继续。说「取消任务」或「停，改成拿绿块」
会停机并撤销旧目标。本地助手会请你重新指定动作和对象，确认新预览后再执行。

打开后可以直接问「进度」，也可以点「预览堆叠」打开执行画面。
右上角的「执行画面」可以随时收起或展开。收起时仿真继续，按 Esc 仍可停止。
展开动作卡里的「动作指令」可以查看和复制仿真指令与回执 JSON。

点 3D 中的 1 号红块或 2 号绿块预览悬停。输入「拿起 1 号并保持」或「把 1 号放到 2 号上」
可以操作任意可见方块。完成拿起后会继续保持夹持，直到放置动作通过 RGB-D 验收。
如果目标被另一块挡住，且最近一次 RGB-D 验收已确认它们的上下关系，系统会先把遮挡物放到根据当前深度画面选出的空位，再重新测量并规划目标动作。关系无法确认时会停止并提示检查画面，不会盲动。
想先检查路径，可以开启「设置 → 文字和语音先预览，再手动执行」。
Mac 版点「本机听写」说一句，点「说完了」结束。在执行卡片点「对比执行前后」查看每步画面。
接近方块时说「等等」或按 Esc，看到 STOP ACK 后说「换成绿块」预览悬停，再说「继续」。
点虚线内的空位后可以说「放这里」。只有抓取结果不确定时才需要重置场景。
关闭页面后，在终端显示的目录中打开 `replay.html` 回看。

## Four-item sorting

In the Mac app, press **⌘N → Sort four items**. For a browser session run
`./robo live --scene PickPlaceAll --seed 2702 --open`. Pick the next item
under the camera or type “cereal next”. Review the order, confirm it, and
press **Run**. A total of four items must appear exactly once. The source
and destination bins are visible in the RGB-D camera. The highlighted ring
marks the active item's destination.

在 Mac App 按 **⌘N → 四件分拣**，默认种子为 2702。可以点画面下的物品，
也可以输入「下一件麦片」。确认顺序后点执行。按默认顺序抓罐头时，可以输入
「下一件面包」并确认。罐头通过验收后，新顺序才会生效。按 Esc 停止并清除排队建议。
抓取后中断需先重置。点击每件的动作卡可以查看前后画面。
待确认的改序建议和仍在生成的改序请求会让机械臂在本件验收后停稳等待。
此时可确认顺序或保留原顺序，再点执行或继续。取消模型请求不会让机械臂自动重启。

Each item is one planning phase. Within the phase the gripper follows nine
steps under local control. Camera and controller readings continue while
Astra prepares a proposal. The app accepts edits only for the same task,
plan, item phase and proposal version. Completed and active items are locked.
An order confirmed during motion takes effect after independent verification.
If an edit is unconfirmed or Astra is still working on an editable order,
Robo finishes the current pick, verifies it, stops and releases the controller.
Review at your own pace. Choose **Confirm order** or **Keep order**, then
press **Run** or **Resume**. Cancelling a pending request at this pause keeps
the original order. An operator stop clears drafts and pending changes.
A late result never starts motion. The
next pick uses a fresh calibrated depth measurement. Endpoints and grip
angles use known upright package shapes and the public workcell dimensions.
Tipped or overlapping packages, occlusion and limited arm reach can cause
failure. This mode only controls the simulated Panda.

### Repeatable evaluation

Run `uv run --locked --group robo-lab python -m vibe.cli.robo.sort_eval --out ./sort-run`
with a new output directory. Open `index.html` for all six trials. The suite
uses seeds 2701–2703, each with can → milk → bread → cereal and cereal →
milk → bread → can. It uses the local depth planner without any model calls.
The fixed denominator includes incomplete runs and errors. Each simulation
records events, a replay, individual placement checks and a separate final
verification. A pass requires every package in its native bin, released and
stable for 20 cycles after retreat, in the requested order. The first stable
cycles appear in `results.json`. These development fixtures measure regression
on known layouts. They do not establish performance on new layouts.

## Mac app

Robo.app runs on Apple Silicon with macOS 14 or later. Its simulator,
CPython and locked dependencies travel inside the app. Local simulation
works offline. On first launch, the app prepares its controller before
enabling movement. Subsequent launches can reuse the cache.

To build locally, install uv and Xcode Command Line Tools, then run
`scripts/macos/build.sh` in a Git checkout. Open `~/Applications/Robo.app`
in Finder. Move an older copy aside before building. Your task library
stays in Application Support. Keep the older copy until the new one passes
`~/Applications/Robo.app/Contents/MacOS/Robo --smoke-test`. This check
creates a temporary session, stops a motion and verifies a hover without
using your API key or microphone. See the [Mac release guide](release/mac.md)
to build and test a ZIP or prepare a notarized prerelease.

Choose **Stack blocks** or **Sort four items** below the chat box. Press
Enter to send and Shift+Enter for a new line. Use ⌘N to name a new task
and choose a seed. Click its title to rename it
and the star to pin it. Use ⌘K to search, ⌘B to toggle the sidebar, ⌘O to
open the recording folder, and ⌘, to switch language, appearance or preview
mode. Use Esc or ⌘. to stop. Ask “status” or “现在的状态” for the current
goal, gripper position and latest check. The local assistant uses command
patterns and scene data. It does not require a language model.

Drag the 3D view to orbit and scroll to zoom. The 3D renderer displays
MuJoCo body transforms. Planning continues to use RGB-D measurements.
The numbered labels track detected top faces and disappear when the camera
loses the measurement. A 3D table click maps to a bounded location on the
work surface. The server checks clearance and frame freshness before preview.
When WebGL 2 is unavailable the camera
view remains usable. Run `node scripts/robo-orbit/build.js --studio` after
installing the locked npm dependencies in that directory to rebuild the renderer.

The desktop task library lives in `~/Library/Application Support/Robo/Tasks`.
Open a previous task to see its final frame and conversation. Press play
to watch from the beginning, or choose **New with same seed** for a fresh
simulation. A closed task never resumes a motion. The browser equivalent
is `./robo live --studio ~/RoboTasks --open`. Choose one of `--studio` and
`--out`. A standalone replay embeds the current task only.

输入框下方可以切换「积木堆叠」和「四件分拣」。按回车发送，Shift+回车换行。
按 ⌘N 新建任务并选择场景种子，按 ⌘K 搜索任务或指令。点击标题可重命名，
点击星标可置顶。打开历史任务会先显示最后一帧和对话，点播放从头回看。
如需重做，选「用相同布局新建」。

### GPT-6.3 Astra image planning

In Robo.app, open **Settings → Assistant → GPT-6.3 Astra**.
Enter an HTTPS Responses API base URL, such as `https://api.openai.com/v1`, and
your API key, then choose **Save locally**. Robo saves the endpoint and key in
`~/.robo/auth.json` as plain text. The folder uses mode `0700` and the file
`0600`. Other programs running as your macOS user can read it. Keep this file
out of repositories and shared backups. Robo does not copy the key into task
recordings or the simulator environment.

Upgrading from Keychain? Select **Import once from Keychain** to copy the
previous key for the same endpoint. macOS may ask for permission once. You
can also enter a new key. **Remove API key** removes the file. Older copies
in Keychain stay available for older builds. A missing file never triggers
automatic reimport.

Compatible gateways must
implement the OpenAI Responses API and accept image input. Requests use the
configured base URL with `/responses` appended. Redirects are refused.

**Test connection** sends only a short text request to the saved endpoint.
A stored key alone does not establish availability. Changing the endpoint
requires entering a key. Network, authorization, rate, timeout and service
errors are displayed separately. The app shows file and network latency
separately. Cancel and Stop invalidate pending requests. A retry sends a
fresh observation and may incur another charge. Common status questions
use local observations even when the model is unavailable.

Each planning request sends the current simulator JPEG, your latest instruction, the
frame number, seed and status, plus up to eight short text messages from the
current task. Switching tasks clears the in-memory conversation. The request
does not include a webcam, microphone recording, desktop capture or prior task
images. The selected API provider receives this data and may charge for it.
Review that provider's privacy and retention terms before use. Responses are
limited to a few typed actions. Robo checks the plan against camera
measurements, and the simulator checks it again. Object-level proposals name
the block to pick or move and the support block for placement. A move with a
visible obstruction is split into a measured staging action and a fresh plan.
A proposed action is only a
preview. You must press **Run** to move the simulated arm. Stop and cancellation
remain local. This integration controls the simulator and does not connect to
physical hardware.

在 Robo.app 中打开「设置 → 对话助手 → GPT-6.3 Astra」。填入
HTTPS Responses API Base URL 和 API Key，选择「保存到本机」。地址和密钥明文保存到
`~/.robo/auth.json`。目录权限为 `0700`，文件权限为 `0600`。同一账户下的其他程序也可读取。
请勿提交或分享这个文件。Robo 不会把密钥写入任务录制或传给仿真进程。

从旧版升级时，可选择「从旧版钥匙串导入一次」。macOS 可能要求这一次授权。
也可以直接输入新密钥并保存。「移除 API Key」会删除本地文件，保留旧版钥匙串条目。
文件缺失时不会自动从钥匙串恢复。

兼容网关需实现 OpenAI Responses API 并支持图像输入。请求会在配置的
Base URL 后追加 `/responses`，遇到重定向会拒绝请求。

每次请求会发送当前仿真 JPEG、最新指令、画面编号、随机种子和状态，以及当前任务
中最多八条简短文字对话。切换任务会清除内存中的对话。请求不包含摄像头、麦克风
录音、桌面画面或其他任务的历史图像。配置的 API 服务商会收到这些信息，且可能
产生费用。使用前请查看服务商的隐私与数据保留规则。模型只能生成少量固定类型的
动作建议，Robo 会根据相机测量检查，仿真器也会再次检查。动作只会先显示预览，必须
手动按「执行」才会让仿真机械臂运动。对象级计划会指出要拿起或移动的方块，以及放置支撑物。
如果当前 RGB-D 画面或最近一次验收记录能确认遮挡关系，系统会先安排安全临时放置，再重新观测并规划后续动作。关系无法确认时会停止并要求检查画面。急停与取消在本机处理。此集成只控制仿真器，
不会连接真实硬件。

In local sorting mode, use affirmative requests such as “milk next”, “cereal last” or “Can you put milk next?”. Two explicit positions may be combined: “cereal last, milk next” has the same meaning as “milk next, cereal last”. A complete four-item order separated by arrows or commas is also accepted. Negations, conditions, duplicate items and unclear combinations produce no new proposal; clarify the request or use the item buttons. Completed and active items stay in place, and every proposal still requires confirmation.

本地分拣支持「下一件牛奶」「麦片最后」，也支持「麦片最后，牛奶下一件」这类明确的两项位置要求。否定、条件和无法确定的表达不会生成新建议，请改为单条肯定指令或点击物品按钮。已完成和正在操作的物品不会被改序，所有建议仍需确认。

## Voice and visual feedback

| Input | Effect |
| --- | --- |
| “Hover over block 2” / “悬停在二号上方” | Hover over green |
| “Pick up block 1 and hold” / “拿起 1 号并保持” | Grasp the requested block and keep holding it |
| “Place block 2 on block 1” / “把 2 号放到 1 号上” | Place green on red, staging a visible blocker if required |
| “Stack block 1 on block 2” / “把 1 号叠到 2 号上” | Place red on green |
| “Preview stack” / “预览堆叠” | Show the path |
| “Stack red on green” / “把红块叠到绿块上” | Start stacking |
| “Switch to green” / “换成绿块” | Local mode: while running, stop and withdraw the old goal first. After STOP ACK, repeat the instruction to preview hovering over green, then confirm execution |
| “Put it here” / “放这里” | Place red at the selected table point |
| “Stop talking” / “别说了” | Interrupt speech playback |
| “Stop” / “停” | Interrupt motion and wait for acknowledgement |
| “Resume” / “继续” | Recompute and start the current goal |

Voice starts disabled. In the Mac app, press **On device** to dictate a
single command with Apple's on-device speech recognition. Tap **Finish** to
end audio input. Grant microphone and speech access when prompted. This option
requires local recognition support for the current language. Audio capture
times out after 15 seconds. Unfinished recognition is discarded on timeout or
when interrupted. Use the keyboard if local speech is unavailable.

In Robo.app, choose **Settings → Voice → Start conversation** with Local
or Astra selected. The microphone stays open across turns, including when you
press Run. Speak to cut off playback and cancel a pending Astra response.
Press **Disconnect** to exit. A stop, a task or language change, or two
minutes of silence also closes the microphone. Use headphones if the speakers
trigger interruptions. Continuous mode requires macOS voice processing and
local dictation. A sustained utterance times out at 20 seconds.

The Mac streams audio to on-device speech recognition, retains a short
in-memory lead-in, and waits about 420 ms after speech before ending input.
An unambiguous interruption like “stop now” can stop motion during
transcription. A bare interim “stop” waits for the completed phrase so
“stop talking” silences the reply while the simulation continues.
Partial target words can preview a target. Continuous conversation
requires manual confirmation before motion. A simple status question is
answered from simulator state. With Astra, other requests send the final
text, recent conversation, current image and task state to your configured
endpoint. API charges may apply. This mode needs no Realtime token.

在 Mac App 的「设置 → 语音对话」中点击「连续对话」。本机转写并播报，
开口即可打断。选 Astra 后，可以在分拣时说「现在到哪了？下一件换成面包」。
模型会收到整句、当前仿真画面、已验收物品和当前任务状态。改序仍须确认。
「停止播报」只让助手安静，仿真继续。「停」在整句确认后请求停止运动并关闭收音，
「急停」和「停下」在收到明确的中间转写时就会触发。语音识别可能出错，
需要立即停止时请使用停止按钮或 Esc。

**Browser mic** uses the browser's speech recognition
service, which may send audio off-device. **Read aloud** uses speech synthesis.
Support varies across browsers. Use headphones to reduce feedback. Interim words
may highlight targets or interrupt motion. Only a completed command can start motion.
The parser supports a small set of English and Chinese phrases. Use Esc if the
browser misses a spoken stop.

**Realtime** is an optional experimental WebRTC observer. Obtain an ephemeral
`ek_` client secret from a trusted server using the
[OpenAI Realtime WebRTC guide](https://developers.openai.com/api/docs/guides/realtime-webrtc/).
Choose a Realtime session with audio and image support. Paste only that short-lived
secret into the Realtime field and press **Realtime** to connect. Press it again to
disconnect. The browser sends microphone audio directly to OpenAI plus sampled
simulator images and goal state. During motion, the app samples changed frames
roughly once per second and can send a new image on speech or completion.
It skips identical consecutive images and can send state alone. Only audio
and transcripts for the current requested response are accepted. API charges may apply. The browser does not capture the desktop
or webcam. The Realtime response can describe the scene. To send free-form typed questions as well, choose OpenAI Realtime in Settings before connecting. A local command still takes precedence. Only the user's input
transcript enters the local command grammar. Generated speech cannot set a verdict.

## Session boundaries

`--seed` defaults to 1203. Use `--port` to choose a loopback port and
`--out NEW_DIR` for a fresh recording directory. The printed URL is specific to
the session. Closing or reloading the owner tab ends it. Launch a new process
for the next session. No physical adapter can be selected.

The camera estimates top faces from RGB-D. A click is projected onto the known
table plane. The controller rejects stale frame selections and stale command
revisions. Each completed action must have a newer observation. A movement
must also finish within 15 mm of its waypoint. The arm halts on a failed
check. Gripper position alone does not prove grasp or placement.
Motion checks run after each control step. Repeated visible target
drift over 25 mm, apparent loss away from the gripper or separation during
transfer can halt a plan. Occlusion near the gripper limits what can be
observed. The camera and simulator checks are specific to this task.

Interactive motion tracks the best measured position and orientation error.
It can keep converging across any number of control cycles. If there is no
measurable improvement for 2.5 seconds of simulation time, it stops and names
the blocked phase. A missing response, lost tracking or a user stop can also
halt motion. Explicit budgets on offline previews and policy runs still apply.

To reverse a verified stack, Robo moves the visible upper block aside and
remeasures the exposed block. A position exchange remembers both original
table locations, uses a free staging location and checks both final positions
within 25 mm on the table. After an interrupted grasp, Robo checks the finger
opening and nearby RGB-D evidence before proposing a vertical test lift.
It must verify the lift before carrying the object. If the grip cannot be
confirmed, inspect the fingers and reset the scene.

If a fixed-angle approach stalls during a table exchange, the simulator
stops and releases the arm. With an open, empty gripper above two visible
blocks, **Preview recovery** can offer a perpendicular grasp. Inspect the
scene and press **Run** to confirm. The recovery keeps the original
destinations and never retries automatically.

The default output is under `robo-runs/`. The local `events.jsonl` and
`replay.html` contain simulator images, text, recognized words and playback
events. They do not contain raw microphone recordings. Playback boundaries
depend on the speech provider. The hardware runtime also writes a separate
trace. Review the files before sharing. The event recording stops at 64 MiB and the app shows a notice.
Live control and Stop remain available. Excessive pending events close the
control connection and halt the simulator.

The interaction design draws on the [Skydive overview](https://openai.com/index/meet-skydive/)
and the public OpenAI Agents SDK implementations of
[WebRTC interruption](https://github.com/openai/openai-agents-js/blob/3b9207ff5d9fb8fd1d6dbe4e2fc70aa48289d04b/packages/agents-realtime/src/openaiRealtimeWebRtc.ts)
and [image input](https://github.com/openai/openai-agents-js/blob/3b9207ff5d9fb8fd1d6dbe4e2fc70aa48289d04b/packages/agents-realtime/src/openaiRealtimeBase.ts).
The numbered references, local speech handling, response isolation and action
review draw on the [OpenSky engineering notes](https://github.com/saadkamal/opensky/blob/3941f8538e5fc6d8d45c97c7cf129e8fedff5582/docs/inside-opensky/README.md).
The continuous mode adapts the [OpenSky speech turn design](https://github.com/saadkamal/opensky/blob/2ad949d6574f1a867fc8bfec9a1c73f3e4bba7cf/app/speech.js)
to Apple's streaming recognizer. Robo implements the control loop locally. Run `node --test tests/cli/robo/voice.test.cjs`
for offline speech event tests. On macOS compile
`swiftc scripts/macos/Dictation.swift tests/cli/robo/SpeechGateTests.swift -o /tmp/robo-speech-tests`
and run `/tmp/robo-speech-tests` to check speech timing without a microphone.
