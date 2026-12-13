const labels={
  referencePreview:['Preview of the original 30 mm and 24 mm pair. The selected recording is loading.','图中为原始 30 毫米与 24 毫米对照，所选记录正在加载。'],
  tune:['Release lab','释放实验'],tuneShort:['Tune','调参'],stepUnit:['steps','步'],
  tuneHeadline:['How fast can the stack settle?','最快多少周期能叠稳？'],
  tuneAbout:['Layout 2025 · 35 MuJoCo recordings','布局 2025 · 35 次 MuJoCo 仿真回放'],
  chosen:['Selection','当前参数'],tuneMetric:['Cell value','格内数值'],
  height:['Target above support (mm)','高于支撑面的目标偏移（毫米）'],
  wait:['Steps','步数'],waitLabel:['Settling steps on retreat','回撤稳定步数'],
  gridLabel:['Recorded release outcomes','已录制的释放结果'],
  threshold:['Pass requires release and 20 consecutive stable cycles.','通过条件为松开积木且连续稳定至少 20 个周期。'],
  pickFast:['Fastest pass','最快通过'],replayPair:['Replay pair','回放对照'],resultsNew:['Next 100 layouts','新 100 个布局'],
  tunedTitle:['Release comparison','释放参数对照'],
  noAction:['No motion','未运动'],selected:['29 mm · 4 steps','29 mm · 4 步'],trim:['Outlier filter','过滤离群点'],
  cloud:['Depth samples','深度采样'],cloudTitle:['Why did A stay still?','为什么 A 停在原地？'],
  rawBand:['Original band','原始采样'],filteredBand:['Filtered band','过滤后'],
  points:['Points kept','保留点数'],spread:['Y span','Y 轴跨度'],widthCheck:['Size check','尺寸检查'],
  bandNote:['The red cube’s upper 3 mm contains one distant point. B keeps points within 40 mm of the mean along both axes, then applies the same size check. At least 90% of the points must remain.','红块顶部 3 毫米内有一个孤立点。B 保留 X 和 Y 两个方向距均值均不超过 40 毫米的点，要求至少保留 90%，再用原尺寸条件验收。'],
  bandCaption:['Top view · RGB-D samples in millimetres','俯视 · RGB-D 采样，单位为毫米'],
  releaseStudy:['Release study','释放实验数据'],recoveryStudy:['Filter study','过滤实验数据'],
  newNote:['29 mm and 4 steps were selected on 2025. The filter was developed on 2297. Layouts 2300–2399 were evaluated after both policies were fixed.','29 毫米、4 步的组合由布局 2025 选出。过滤策略参考了布局 2297。两者固定后才测试 2300–2399。'],
  followup:['Subsequent evaluations','后续复测'],openPair:['Open replay','查看回放'],

  lab:['Stack Lab','堆叠实验室'],language:['中文','English'],reproduce:['Reproduce','复现实验'],
  evidence:['Run evidence','实验记录'],compare:['Compare','对照'],leftOnly:['Baseline only','只看基线'],rightOnly:['Candidate only','只看候选'],
  arm:['Arm','全景'],gripper:['Gripper','夹爪'],top:['Top','俯视'],camera:['Camera','相机'],
  full:['Fullscreen','全屏'],reset:['Reset view','复位视角'],zoomIn:['Zoom in','放大'],zoomOut:['Zoom out','缩小'],
  play:['Play','播放'],pause:['Pause','暂停'],prev:['Previous frame','上一帧'],after:['Next frame','下一帧'],
  timeline:['Simulation time','仿真时间'],speed:['Speed','速度'],seed:['Seed','种子'],
  motion:['Motion targets reached','运动目标到位'],confirmed:['Matching initial observations. Both runs confirmed stop, disarm, lease release and shutdown.','初始观测匹配。两次运行均已确认停止、解除武装、释放租约并关闭。'],
  share:['Share moment','分享此刻'],copied:['Copied','已复制'],copy:['Copy command','复制命令'],close:['Close','关闭'],
  policy:['Policy','策略'],viewCode:['View policy source','查看策略源码'],download:['Download policy','下载策略'],
  compareCode:['Compare code','对比代码'],allCode:['All lines','全部行'],seekEnd:['Go to action end','跳到动作结束时刻'],
  sameSource:['No line changes','代码行相同'],tooDifferent:['Too many changes to display','改动过多，无法显示差异'],
  saved:['Fixed coordinates','固定坐标'],rgbd:['RGB-D','深度估计'],clearance:['Clearance','避让策略'],axis:['Axis choice','选轴策略'],
  baseline:['Baseline','基线'],candidate:['Candidate','候选'],gentle:['Lower release','低位释放'],
  passed:['Passed','通过'],failed:['Failed','未通过'],error:['Motion stopped','动作中止'],unknown:['Unverified','未验收'],
  stable:['Stable cycles','稳定周期'],axisError:['Max. axis error','最大轴向误差'],status:['Task check','任务验收'],
  matched:['Matched start','起始匹配'],pair:['Stack comparison','堆叠策略对照'],
  improvement:['Failed → passed','未通过 → 通过'],regression:['Passed → failed','通过 → 未通过'],
  both_passed:['Both passed','均通过'],both_failed:['Both failed','均未通过'],inconclusive:['Inconclusive','无法判定'],
  replay:['Recorded simulation','仿真回放'],zero:['0 model calls','未调用模型'],
  noFull:['Fullscreen unavailable','该浏览器无法全屏'],fallback:['No WebGL 2 · Camera samples','当前环境不支持 WebGL 2，已切换到相机采样'],
  checkout:['Get the source on GitHub','在 GitHub 获取源码'],
  note:['Two runs from the same initial observation. The simulator checks the stack after the final action.','从同一初始观测开始的两次仿真。模拟器在最后一个动作结束后独立验收。'],
  originals:['Run from the repository root with uv installed. The archived policies came from earlier model runs. The other examples are hand-written.','安装 uv 后，在仓库根目录运行。归档策略由模型在原实验中生成，其他示例为手写。'],
  local:['From a source checkout with uv installed. Replace the example filenames with the reviewed policies matching the recorded hashes.','需已安装 uv 的源码目录。将示例文件名换成与记录哈希一致、已审查的策略文件。'],
  scope:['The 3D view reconstructs 20 Hz simulation poses. Table graphics, lighting and materials are illustrative. The camera view samples the recording. Policies had RGB-D access with H1 off.','3D 场景由 20 Hz 记录的仿真姿态重建。桌面图案、灯光和材质仅用于展示。相机视图取自录屏采样。策略可读 RGB-D 观测，H1 已关闭。'],
  start:['Initial observation','初始观测'],verdict:['Pair verdict','配对结论'],
  required:['Stack requires release and at least 20 consecutive stable cycles. A stopped motion can end a run before verification.','堆叠验收要求释放积木后连续稳定至少 20 个周期。动作提前中止可能导致任务未验收。'],
  move_to:['Move','移动'],gripper_open:['Open','松开'],gripper_close:['Close','夹紧'],
  grasp:['Grasp','抓取'],lift:['Lift','抬起'],descent:['Descend','下降'],finish:['Finish','结束'],
  first:['Start','开始'],release:['Release','释放'],
  fingers:['Jaws only','仅显示夹指'],saveView:['Save view','保存视图'],
  saveTip:['Save this moment as HTML, including policy source and camera samples','导出此刻的 HTML，内含策略源码和相机采样'],
  failedCopy:['Clipboard unavailable','剪贴板不可用'],
  scores:['Stack100 results','Stack100 结果'],scoreTitle:['How often did the stack hold?','叠稳了多少次？'],
  scoreIntro:['100 matched starts per set. Every run counts. A motion stop ends the trial before verification.','每组有 100 个匹配的起点，所有运行均计入。动作中止的试验未进行验收。'],
  originalSet:['First 100','前 100 组'],freshSet:['Next 100','后 100 组'],
  rgbd5:['RGB-D + 2 cycles','深度估计 + 2 周期'],axis3:['Axis only','仅选轴'],axis5:['Axis + 2 cycles','选轴 + 2 周期'],
  stopped:['Stopped','中止'],cycles:['Control cycles','控制周期'],stableCount:['Stable cycles','稳定周期'],
  pickSeed:['Layout','布局'],outcome:['Outcome','结果'],paper:['Method and data','方法与数据'],
  lowerNote:['Lower release uses the axis policy with the release target 6 mm lower. It was developed on seed 2025 before the next 100 layouts were tested.','低位释放在选轴策略的基础上将释放目标降低 6 毫米。改动参考了种子 2025，随后在后 100 个布局中测试。'],
};

const examples={
  2297:[
    ['One outlier','一个离群点'],
    ['Can one point stop the arm?','一个点能让机械臂停住吗？'],
    ['A rejects the red cube’s apparent 90.28 mm span and never moves. B excludes one isolated depth sample. The remaining 46 points span 42.32 mm along Y.', 'A 测得红块跨度为 90.28 毫米，超出范围，全程未动。B 排除一个孤立深度点后，剩余 46 个点的 Y 轴跨度是 42.32 毫米。']
  ],
  1203:[
    ['Missed grasp','抓空'],
    ['Why did the gripper miss?', '为什么会抓空？'],
    ['Both arms reach every target. A uses coordinates from another layout. B estimates the cube centers from depth before moving.', '两个机械臂都到达了全部运动目标。A 沿用了另一布局的坐标，B 在移动前从深度数据估算两块积木的中心。']
  ],
  1204:[
    ['Blocked descent','下降受阻'],
    ['What blocks the descent?','什么挡住了夹爪？'],
    ['A stops after 72 cycles on the way down. B changes the jaw direction above the cubes and completes the grasp.','A 下降 72 个控制周期后仍未到位。B 在积木上方改变夹爪方向，完成了抓取。']
  ],
  1217:[
    ['Jaw direction','夹爪方向'],
    ['Which way should the jaws close?','夹爪应该沿哪一轴闭合？'],
    ['A rotates the gripper for nearby cubes. Here that approach stops short. B compares X and Y separation and keeps the default angle.', 'A 在积木靠近时旋转夹爪，这次下降未能到位。B 比较两轴的间距后保留默认角度。']
  ],
  2025:[
    ['Release height','释放高度'],
    ['What changes in 6 mm?','降低 6 毫米有何不同？'],
    ['Watch the red cube wobble after A lets go. B lowers the release target by 6 mm. Stable cycles rise from 14 to 25, with two more control cycles overall.', 'A 松开夹爪后，红块出现晃动。B 把释放目标降低 6 毫米，连续稳定周期从 14 增至 25，总控制周期多了 2 个。']
  ],
  1225:[
    ['Settling time','稳定时间'],
    ['Is the stack stable yet?','积木已经稳了吗？'],
    ['The cubes look stacked in both trials. A records 19 stable cycles. B adds two settling steps after release and clears the 20-cycle requirement.', '两次看上去都叠好了。A 记录了 19 个稳定周期。B 在释放后的回撤中多等待两个周期，达到了连续稳定 20 周期的要求。']
  ]
};

export const tr=(key,lang)=>labels[key]?.[lang] ?? key;
export const story=(seed,lang)=>examples[seed]?.map(s=>s[lang]);
