# hardware/torso 组

[English](../../../../docs/node/eos/hardware/torso.md)，[命令转换实现](../../../../src/plugin/node/command.cpp)，[观测输出实现](../../../../src/plugin/node/observation.cpp)

躯干节点控制 RoboCasa 躯干升降并报告实测关节位置。在 `0.2.8` 候选中，预设 `lift` 将 `eos.hardware.torso.normalized_axes@v0.2` 绑定到 `robocasa/torso/torso`。

## 端口

获准的升降命令推进一个 Gym 步，观测输出实测关节位置。

**`command`**。可选输入，`normalized_axes_command@v0.2`。\
发送归一化升降轴。

**`observation`**。可选输出，`joint_channels@v0.1`。\
发布设备测量值。

**`receipt`**。输出声明，`command_receipt@v0.2`。\
声明关联服务回复。

两个可连线端口均使用 `in_process` 传输及 `event` 交付。回执使用 `none` 传输及 `declaration` 交付。

## 类型

示例用 Protobuf 文本格式展示载荷字段，序列化以所属契约为准。

**`command`**

可选 `command` 输入使用 `normalized_axes_command@v0.2`。载荷必须且只能包含 `axes` 和 `lease_ms`。轴对象恰好包含一个 `[-1,1]` 内的有限 `lift`；租期为从 1 到所选限制（至多 1000 ms）的整数。没有默认值，未知字段被拒绝。这些是无量纲控制器输入。一条获准命令执行一个同步 Gym 步。租期必须覆盖实际控制步长，否则在运动前拒绝；这约束仿真时间，不声明自主运动或墙钟看门狗。端口契约为 `{owner:"isos",id:"normalized_axes_command@v0.2",version:"1.0"}`。

```textproto
axes {
  lift: 0.25
}
lease_ms: 100
```

**`observation`**

示例中的 `lift_joint` 代表所选设备报告的关节名称。节点通过 `observation` 输出真实躯干关节状态 `joint_channels@v0.1`。输出包含样本元数据和 `channels`。关节位置使用关节局部坐标。`sample.frame_id` 取自硬件 profile，发现图使用示例中的 `joint_local`，预设使用设备 ID。每个通道包含实际关节 `name`、有限 `value` 和 `unit`（移动关节为 `m`，转动关节为 `rad`）。缺失测量保持不可用。端口契约为 `{owner:"eos",id:"joint_channels@v0.1",version:"0.1"}`，使用硬件 profile 的频率及字节上限。私有 `command_result` 回执由宿主接收。

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 5
  frame_id: "joint_local"
}
channels {
  name: "lift_joint"
  value: 0.12
  unit: "m"
}
```

**`receipt`**

`receipt: command_receipt@v0.2` 仅声明关联服务回复，`observation` 提供实测关节数据。

## 限制与安全

Stop 关闭准入并要求整机证明。

**`command`**

租期须覆盖实际控制步长。

**`observation`**

缺失测量保持不可用。

**`receipt`**

私有回执由宿主接收。

执行器端口使用 Dispatcher 服务。回执报告命令结果，通过观测验证实测状态，Stop 另行取证。匹配的服务拒绝会保留错误，载荷被提前拒绝或传输失败时，适配器不会产生成功回执。

RoboCasa 工作进程每代最多保留 4,096 个不同命令标识。达到上限后，服务在执行前拒绝新标识，完全相同的重试仍可返回保留结果。

### 准入与兼容性

EOS 校验运行、精确软件包及所选部件，再由 Dispatcher 放行类型化命令。插件再次验证标准载荷并映射到私有服务线路，不转发额外字段。坐标系、关节顺序、模式或载荷错误，以及服务不可用，都不会产生成功回执。命令在载荷之外携带所有者提供的运行／修订与持久身份。Stop 关闭准入并要求整机证明；超时或缺失证明仍为未知。

截至 `0.2.7` 的精确版本保留旧插件字段、契约元数据及 `state` 输出。`0.2.8` 候选使用新的软件包固定版本；保存图必须明确选择其 `observation` 输出。运行时所有者为旧元数据保留旧转换。构建或验证候选不等于发布或安装发行版。

### 载体、设置与可用性

预设 `lift` 使用 `mujoco-v2`，`adapter.settings.service_instance="robocasa"`，`device_id="robocasa/torso/torso"`。节点无额外 `settings`，`movement.modes` 为 `normalized_axes`，`movement.limits.max_velocity_lease_ms=1000`，`observation.max_rate_hz=50`，`observation.max_payload_bytes=65536`。插件接受 1–64 个名称各异的有限测量通道；名称最多 64 字节。预设读取健康状态的间隔为 `health_timing.poll_interval_ms=100`，超过 `stale_after_ms=500` 后视为过期。

## 参考位置

参见[分组声明](../../../../tools/node/eos/hardware/torso.py)。运行控制见[适配器指南](../../../core/adapter_cn.md)。
