# Robo Live

Run `./robo live --open` from the checkout with [uv installed](getting-started.md).
A single local tab controls a MuJoCo Panda in the Stack scene. Text, pointer and
simulation work without an API key. Use **中文** or **EN** to switch languages.

1. Choose **Preview stack** to inspect the approach, lift and release path.
   No motion is dispatched. The white marker follows the gripper. Click the
   zoom control to see the wider camera view.
2. Click a block to preview a hover. Click an empty spot inside the dashed
   region to place the red block. **Run** executes the displayed goal.
3. During motion, press **Esc**, click the image or say “stop”. Look for
   **STOP ACK** and the control cycle. After the stop, select a new target or
   resume. The controller takes a fresh observation. After any attempt to grip,
   reset the scene before another run. Close the session if the stop is unconfirmed.
4. **Check stack** tests whether the red block is released and rests on green
   for at least 20 consecutive stable simulation cycles. The result comes from the
   simulator. Hover and placement have their own end-position checks.
5. Close the tab and open the printed `replay.html`. Scrub the camera, inputs,
   speech events, commands, receipts and verdict on one timeline.

点击「预览堆叠路径」后，输入「把红块叠到绿块上」开始执行。
接近方块时说「等等」或按 Esc，看到 STOP ACK 后说「换成绿块」预览悬停，再说「继续」。
点虚线内的空位后可以说「放这里」。已尝试抓取时请先重置场景。
关闭页面后，在终端显示的目录中打开 `replay.html` 回看。

## Voice and visual feedback

| Input | Effect |
| --- | --- |
| “Preview stack” / “预览堆叠” | Show the path |
| “Stack red on green” / “把红块叠到绿块上” | Start stacking |
| “Switch to green” / “换成绿块” | Interrupt a running plan and preview hovering over green |
| “Put it here” / “放这里” | Place red at the selected table point |
| “Stop talking” / “别说了” | Interrupt speech playback |
| “Stop” / “停” | Interrupt motion and wait for acknowledgement |
| “Resume” / “继续” | Recompute and start the current goal |

Voice starts disabled. **Browser mic** uses the browser's speech recognition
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
simulator images and goal state (roughly once per second during motion and on
speech turns). API charges may apply. The browser does not capture the desktop
or webcam. The Realtime response can describe the scene. Only the user's input
transcript enters the local command grammar. Generated speech cannot set a verdict.

## Session boundaries

`--seed` defaults to 1203. Use `--port` to choose a loopback port and
`--out NEW_DIR` for a fresh recording directory. The printed URL is specific to
the session. Closing or reloading the owner tab ends it. Launch a new process
for the next session. No physical adapter can be selected.

The camera estimates top faces from RGB-D. A click is projected onto the known
table plane. The controller rejects stale frame selections and stale command
revisions. Motion checks run after each control step. Repeated visible target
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
Robo implements the control loop locally.
