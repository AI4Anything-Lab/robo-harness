# Robo Live

Run `./robo live --open` from the checkout with [uv installed](getting-started.md).
A single local tab controls a MuJoCo Panda in the Stack scene. Text, pointer and
simulation work without an API key. Use **中文** or **EN** to switch languages.

1. Choose **Preview a stack** to inspect the approach, lift and release path.
   No motion is dispatched. The white marker follows the gripper. Click the
   zoom control to see the wider camera view.
2. Click **1** (red) or **2** (green) in 3D to preview a hover. Choose **Top**
   and click an empty spot inside the dashed area to mark a destination for red.
   The camera supports the same selections. **Run** executes the displayed goal.
3. During motion, press **Esc**, click the camera image or say “stop”. Look for
   **STOP ACK** and the control cycle. After the stop, select a new target or
   resume. The controller takes a fresh observation. After any attempt to grip,
   reset the scene before another run. Close the session if the stop is unconfirmed.
4. **Check stack** tests whether the red block is released and rests on green
   for at least 20 consecutive stable simulation cycles. The result comes from the
   simulator. Hover and placement have their own end-position checks.
5. Open **Compare before & after** in a motion card. Select a step to see its
   two observed frames and, for movement, the final gripper error.
6. Close the tab and open the printed `replay.html`. Scrub the camera, inputs,
   speech events, commands, receipts and verdict on one timeline. In replay,
   click a comparison image to seek to that frame.

点 3D 中的 1 号红块或 2 号绿块预览悬停。输入「把 1 号叠到 2 号上」开始执行。
想先检查路径，可以开启「偏好设置 → 文字和语音先预览，再手动执行」。
Mac 版点「本机听写」说一句，点「说完了」结束。在执行卡片点「对比执行前后」查看每步画面。
接近方块时说「等等」或按 Esc，看到 STOP ACK 后说「换成绿块」预览悬停，再说「继续」。
点虚线内的空位后可以说「放这里」。已尝试抓取时请先重置场景。
关闭页面后，在终端显示的目录中打开 `replay.html` 回看。

## Mac app

On an Apple Silicon Mac with uv and Xcode Command Line Tools, run
`scripts/macos/build.sh` from the checkout. Open `~/Applications/Robo.app`
in Finder. This local build is signed ad hoc. It needs the same Mac's uv
and Python installation and provisions roughly 1 GB of simulator packages
in `~/Library/Application Support/Robo/Runtime`. The app includes its own
copy of the application code. Move an older app aside before rebuilding.

Press ⌘N to start a task with a name and seed. Click its title to rename it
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
Click a previous entry to review its recording or start a fresh simulation
with its seed. A closed task never resumes a motion. The browser equivalent
is `./robo live --studio ~/RoboTasks --open`. Choose one of `--studio` and
`--out`. A standalone replay embeds the current task only.

## Voice and visual feedback

| Input | Effect |
| --- | --- |
| “Hover over block 2” / “悬停在二号上方” | Hover over green |
| “Stack block 1 on block 2” / “把 1 号叠到 2 号上” | Start stacking red on green |
| “Preview stack” / “预览堆叠” | Show the path |
| “Stack red on green” / “把红块叠到绿块上” | Start stacking |
| “Switch to green” / “换成绿块” | Interrupt a running plan and preview hovering over green |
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
or webcam. The Realtime response can describe the scene. To send free-form typed questions as well, choose OpenAI Realtime in Preferences after connecting. A local command still takes precedence. Only the user's input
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

The default output is under `robo-runs/`. The local `events.jsonl` and
`replay.html` contain simulator images, text, recognized words and playback
events. They do not contain raw microphone recordings. Playback boundaries
depend on the speech provider. The hardware runtime also writes a separate
trace. Review the files before sharing. A 64 MiB event log limit or excessive
pending events ends the session early.

The interaction design draws on the [Skydive overview](https://openai.com/index/meet-skydive/)
and the public OpenAI Agents SDK implementations of
[WebRTC interruption](https://github.com/openai/openai-agents-js/blob/3b9207ff5d9fb8fd1d6dbe4e2fc70aa48289d04b/packages/agents-realtime/src/openaiRealtimeWebRtc.ts)
and [image input](https://github.com/openai/openai-agents-js/blob/3b9207ff5d9fb8fd1d6dbe4e2fc70aa48289d04b/packages/agents-realtime/src/openaiRealtimeBase.ts).
The numbered references, local speech handling, response isolation and action
review draw on the [OpenSky engineering notes](https://github.com/saadkamal/opensky/blob/3941f8538e5fc6d8d45c97c7cf129e8fedff5582/docs/inside-opensky/README.md).
Robo implements the control loop locally. Run `node --test tests/cli/robo/voice.test.cjs`
for offline speech event tests.
