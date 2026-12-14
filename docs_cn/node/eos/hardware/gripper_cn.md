# hardware/gripper 组

[English](../../../../docs/node/eos/hardware/gripper.md)，[命令转换实现](../../../../src/plugin/node/command.cpp)，[观测输出实现](../../../../src/plugin/node/observation.cpp)

夹爪节点打开或闭合夹爪，并报告实测状态。在 `0.2.8` 候选中，两种后端均使用 `eos.hardware.gripper.binary@v0.2`。原生预设 `gripper` 选择 `gripper-0`。

## 端口

命令发往所选设备，测量值和关联服务回复分别交付。

**`command`**。可选输入，`gripper_binary_command@v0.2`，`command`。\
打开或闭合夹爪。

**`observation`**。可选输出，`gripper_state@v0.2`，`observation`。\
发布设备测量值。

**`receipt`**。输出声明，`command_receipt@v0.2`，`event`。\
声明EOS 通过 Dispatcher 返回关联服务回复。该声明使用 `none` 传输和 `declaration` 交付。

可连线端口声明 `in_process` 传输、`event` 交付和 `required:false`。端口连线可选，但已提交消息中的必填字段不能省略。

## 类型

示例用 Protobuf 文本格式展示载荷字段，序列化以所属契约为准。

**`command`**\
`gripper_binary_command@v0.2`，`isos`／`1.0`

| 字段 | 类型／单位 | 必填条件与含义 |
| --- | --- | --- |
| `action` | 字符串／— | 必填，`open` 张开或 `close` 闭合。 |

不接受 `close:true`、布尔类型的 `action`，也不提供力或目标百分比输入。

所有输入字段无默认值，禁止额外字段。以下示例仅为 `command` 的 payload，运行身份等信息由 EOS 在外层提供。

```textproto
action: "close"
```

**`observation`**\
`gripper_state@v0.2`，`eos`／`0.2`

以下字段均必填，无缺失默认值；数组按相同索引对应。

| 输出 payload 字段 | 类型／单位 | 原生含义 |
| --- | --- | --- |
| `sample` | 对象／— | 必填，来源采样信息，见下文。 |
| `channels` | 数组／— | 必填，原生输出包含一个通道。 |
| `channels[0].name` | 字符串／— | `opening`。 |
| `channels[0].value` | 有限数值／% | 驱动关节百分比 0–100；当前原生实现数值越大越接近闭合。 |
| `channels[0].unit` | 字符串／— | `%`。 |

`sample` 的结构如下：

| 字段 | 类型／单位 | 原生值或含义 |
| --- | --- | --- |
| `source_time_ns` | 非负整数／ns | 来源仿真时间，不是现实时间。 |
| `clock` | 字符串／— | `simulation`。 |
| `sequence` | 非负整数／— | 来源物理步序号；重复读取同一状态可能不变。 |
| `frame_id` | 字符串／— | `gripper-0`。 |

以下为载荷示例值。

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 50
  frame_id: "gripper-0"
}
channels {
  name: "opening"
  value: 42.0
  unit: "%"
}
```

原生输出虽名为 `opening`，不能将 100 理解为完全张开；该值也不证明抓取成功或表示标定力。

**`receipt`**\
`command_receipt@v0.2`，—

EOS 通过 Dispatcher 返回关联服务回复。该声明使用 `none` 传输和 `declaration` 交付。

## 限制与安全

EOS 对设备命令执行准入。Stop 要求整机证明，证明缺失或不完整时结果仍为未知。

**`command`**\
输入无效、超限或服务不可用时，命令无法成功执行。

**`observation`**\
原生预设的准入上限为 50 Hz 和 65,536 字节。

**`receipt`**\
宿主接收命令结果，Stop 使用独立的生命周期证明。

执行器端口使用 Dispatcher 服务。回执报告命令结果，通过观测验证实测状态，Stop 另行取证。匹配的服务拒绝会保留错误，载荷被提前拒绝或传输失败时，适配器不会产生成功回执。

RoboCasa 工作进程每代最多保留 4,096 个不同命令标识。原生服务每代的运动命令表上限为 65,536，Stop 使用独立表。达到上限后，服务在执行前拒绝新标识，完全相同的重试仍可返回保留结果。

### 设置与可用性

原生和 RoboCasa 预设均在 `movement.modes` 中声明 `binary`，`movement.limits` 为空。动作仅接受 `open` 或 `close`。预设读取健康状态的间隔为 `health_timing.poll_interval_ms=100`，超过 `stale_after_ms=500` 后视为过期。

节点无额外用户设置。适配器须提供 `service_instance:"native"`、`device_id:"gripper-0"`；观测上限为 50 Hz、65,536 字节，不保证实际采样频率。控制须经 EOS Dispatcher 准入，格式错误、越界或服务不可用时不能成功执行。命令回执与 `observation` 分开；`command_result` 是宿主回调消息，不是可连线输出端口。Stop 是独立生命周期操作，缺失或部分停止证明仍为 `unknown`；回执不等于 Stop 证明。错误码和停止机制见[运行控制](../../../core/adapter_cn.md)。

`0.2.7` 及更早的精确包保留旧字段、元数据和 `state` 输出；`0.2.8` 图须明确选择 `observation`。本页不代表候选包已发布。

### RoboCasa 差异

同一节点类型的预设节点 `hand` 使用 `robocasa` 服务的 `robocasa/gripper/right-gripper`，输入输出端口及 `action` 格式相同。工作进程报告控制器实际的关节名称和位置，滑动关节使用米，转动关节使用弧度。适配器接受 1–32 个名称各异的有限通道，名称最长 64 字节。样本使用工作进程的测量时钟，当前为 `simulation`。关节位置使用关节局部坐标。`sample.frame_id` 取自硬件 profile，发现图使用 `joint_local`，预设使用设备 ID。旧版工作进程回复可使用备用名称 `left_finger` 和 `right_finger`。

## 参考位置

参见[分组声明](../../../../tools/node/eos/hardware/gripper.py)。
