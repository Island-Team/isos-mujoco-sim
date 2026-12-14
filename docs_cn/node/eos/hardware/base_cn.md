# hardware/base 组

[English](../../../../docs/node/eos/hardware/base.md)，[命令转换实现](../../../../src/plugin/node/command.cpp)，[观测输出实现](../../../../src/plugin/node/observation.cpp)

底盘节点控制移动底盘并报告实测运动。在 `0.2.8` 候选中，原生预设 `drive` 将 `eos.hardware.base.device@v0.2` 绑定到 `base-0`。RoboCasa 的 `mobile` 预设提供归一化输入和速度保持输入。

## 端口

命令发往所选设备，测量值和关联服务回复分别交付。

**`command`**。可选输入，`base_twist_command@v0.2`，`command`，RoboCasa `normalized_axes_command@v0.2`。\
发送目标速度（原生）或归一化平面轴（RoboCasa）。

**`twist`**。可选输入（RoboCasa），`base_twist_hold_command@v0.2`。\
在租期内保持机体坐标系中的目标速度。

**`observation`**。可选输出，`base_state@v0.2`，`observation`，RoboCasa `pose_state@v0.2`。\
发布设备测量值。

**`receipt`**。输出声明，`command_receipt@v0.2`，`event`。\
声明EOS 通过 Dispatcher 返回关联服务回复。该声明使用 `none` 传输和 `declaration` 交付。

可连线端口声明 `in_process` 传输、`event` 交付和 `required:false`。端口连线可选，但已提交消息中的必填字段不能省略。

## 类型

示例用 Protobuf 文本格式展示载荷字段，序列化以所属契约为准。

**`command`**\
`base_twist_command@v0.2`，`isos`／`1.0`

| 字段 | 类型／单位 | 必填条件与含义 |
| --- | --- | --- |
| `frame_id` | 字符串／— | 必填 `base_link`，速度采用机体坐标系。 |
| `vx_m_s`、`vy_m_s` | 有限数值／m/s | 必填，X/Y 方向速度；向量模不超过 1.0。 |
| `yaw_rate_rad_s` | 有限数值／rad/s | 必填，偏航速率，绝对值不超过 1.5。 |
| `lease_ms` | 整数／ms | 必填，1–1000，命令有效期，按仿真时间计。 |

命令指定速度，不是目标位置。例如下例表示以 X 方向 0.2 m/s、偏航 0.05 rad/s 运行 100 ms 仿真时间。

所有输入字段无默认值，禁止额外字段。以下示例仅为 `command` 的 payload，运行身份等信息由 EOS 在外层提供。

```textproto
frame_id: "base_link"
vx_m_s: 0.2
vy_m_s: 0.0
yaw_rate_rad_s: 0.05
lease_ms: 100
```

RoboCasa，`normalized_axes_command@v0.2`，`isos`／`1.0`

必须提供示例中的全部轴和整数 `lease_ms`。轴值为 [−1, 1] 内的无量纲有限值。

```textproto
axes {
  x: 0.2
  y: 0
  yaw: 0
}
lease_ms: 100
```

**`twist`**\
`base_twist_hold_command@v0.2`，`isos`／`1.0`

使用原生速度字段，`lease_ms` 可省略。

```textproto
frame_id: "base_link"
vx_m_s: 0.2
vy_m_s: 0
yaw_rate_rad_s: 0
```

**`observation`**\
`base_state@v0.2`，`eos`／`0.2`

以下字段均必填，无缺失默认值；数组按相同索引对应。

| 输出 payload 字段 | 类型／单位 | 原生含义 |
| --- | --- | --- |
| `sample` | 对象／— | 必填，来源采样信息，见下文。 |
| `x_m`、`y_m` | 有限数值／m | 必填，世界坐标系平面位置。 |
| `yaw_rad` | 有限数值／rad | 必填，世界坐标系平面朝向。 |
| `vx_m_s`、`vy_m_s` | 有限数值／m/s | 必填，机体坐标系实测线速度。 |
| `yaw_rate_rad_s` | 有限数值／rad/s | 必填，实测偏航速率。 |

`sample` 的结构如下：

| 字段 | 类型／单位 | 原生值或含义 |
| --- | --- | --- |
| `source_time_ns` | 非负整数／ns | 来源仿真时间，不是现实时间。 |
| `clock` | 字符串／— | `simulation`。 |
| `sequence` | 非负整数／— | 来源物理步序号；重复读取同一状态可能不变。 |
| `frame_id` | 字符串／— | `world`。 |

以下为载荷示例值。

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 50
  frame_id: "world"
}
x_m: 0.1
y_m: 0.0
yaw_rad: 0.02
vx_m_s: 0.2
vy_m_s: 0.0
yaw_rate_rad_s: 0.05
```

命令采用 `base_link` 坐标系；观测位姿采用 `world`，其中线速度仍采用机体坐标系。租期按仿真时间到期，不是现实时间看门狗或 Stop 证明。

RoboCasa，`pose_state@v0.2`，`eos`／`0.2`

报告以米为单位的位置和按 xyzw 排列的单位四元数。

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 5
  frame_id: "world"
}
position_m: [0.4, 0, 0.5]
orientation_xyzw: [0, 0, 0, 1]
```

**`receipt`**\
`command_receipt@v0.2`，—

EOS 通过 Dispatcher 返回关联服务回复。该声明使用 `none` 传输和 `declaration` 交付。

## 限制与安全

EOS 对设备命令执行准入。Stop 要求整机证明，证明缺失或不完整时结果仍为未知。

**`command`**\
输入无效、超限或服务不可用时，命令无法成功执行。

**`twist`**\
RoboCasa 适配器另提供使用 `base_twist_hold_command@v0.2` 的 `twist` 输入。命令坐标系为 `base_link`，位姿观测仍使用世界坐标系。已验证的 PandaOmron 控制器允许平面速度模长不超过 1 m/s，偏航角速度绝对值不超过 1.5 rad/s。工作进程在租约内跨步保持目标。省略租约时使用硬件默认的 1000 ms，并受所选运动限制约束。租期必须覆盖实际控制步长。RoboCasa 速度保持使用单调时钟计时。后续速度命令替换目标，零速度、租约到期或 Stop 清除目标。归一化底盘命令清除保持的速度目标，并执行一步。

**`observation`**\
原生预设的准入上限为 50 Hz 和 65,536 字节。

**`receipt`**\
宿主接收命令结果，Stop 使用独立的生命周期证明。

执行器端口使用 Dispatcher 服务。回执报告命令结果，通过观测验证实测状态，Stop 另行取证。匹配的服务拒绝会保留错误，载荷被提前拒绝或传输失败时，适配器不会产生成功回执。

RoboCasa 工作进程每代最多保留 4,096 个不同命令标识。原生服务每代的运动命令表上限为 65,536，Stop 使用独立表。达到上限后，服务在执行前拒绝新标识，完全相同的重试仍可返回保留结果。

### 设置与可用性

原生预设的 `movement.modes` 为 `body_velocity`，`movement.limits` 项为 `max_linear_m_s=1.0`、`max_angular_rad_s=1.5`、`max_velocity_lease_ms=1000`。原生命令使用 `base_link`，观测使用世界坐标。RoboCasa 预设启用 `normalized_axes`，租期上限同为 1000 ms。若接线 `twist`，为已经验证支持该模式的控制器显式启用 `body_velocity`，提供线速度和角速度上限，并将命令帧设为 `base_link`。预设读取健康状态的间隔为 `health_timing.poll_interval_ms=100`，超过 `stale_after_ms=500` 后视为过期。

节点无额外用户设置。适配器须提供 `service_instance:"native"`、`device_id:"base-0"`；观测上限为 50 Hz、65,536 字节，不保证实际采样频率。控制须经 EOS Dispatcher 准入，格式错误、越界或服务不可用时不能成功执行。命令回执与 `observation` 分开；`command_result` 是宿主回调消息，不是可连线输出端口。Stop 是独立生命周期操作，缺失或部分停止证明仍为 `unknown`；回执不等于 Stop 证明。错误码和停止机制见[运行控制](../../../core/adapter_cn.md)。

`0.2.7` 及更早的精确包保留旧字段、元数据和 `state` 输出；`0.2.8` 图须明确选择 `observation`。本页不代表候选包已发布。

### RoboCasa 差异

类型 `eos.hardware.base.normalized_axes@v0.2`，预设节点 `mobile` 使用 `robocasa` 服务的 `robocasa/base/mobile-base`。

输入必须且只能包含 `axes:{x,y,yaw}` 和整数 `lease_ms`（1–1000，且不超过所选限制）。轴值为 `[-1,1]` 无量纲有限控制输入，不是米或弧度。每条命令执行一个同步 Gym 步，租期须覆盖实际控制步长。输出为世界坐标系位置和单位 `xyzw` 四元数，样本时间来自工作进程的测量时钟（当前为 `simulation`）；不伪造速度。

## 参考位置

参见[分组声明](../../../../tools/node/eos/hardware/base.py)。
