观察 Robo 设备当前状态、当前 `run_id` 的命令追踪，以及工作区 Git 状态。可用时返回有界 RGB 证据帧并注入支持视觉的模型上下文；高频传感器流和连续原始视频不会进入模型。观察用于理解物理变化，任务是否完成仍须调用 `robo_verify`。

工具结果的 `snapshot` 是 DeviceSnapshot；策略内 `observe()` 直接返回这个 DeviceSnapshot，没有额外的 snapshot 包装层。RGB-D 表面帧位于 `snapshot.state.perception.surface_frame`，不在 `snapshot.state.surface_frame`；表面查询传同次观测的 `snapshot.sequence`。设备是否支持表面查询以 Manifest 为准。
