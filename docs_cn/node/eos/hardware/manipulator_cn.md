# hardware/manipulator 组

[English](../../../../docs/node/eos/hardware/manipulator.md)，[命令转换实现](../../../../src/plugin/node/command.cpp)，[观测输出实现](../../../../src/plugin/node/observation.cpp)

机械臂节点控制机械臂并报告实测关节或末端状态。在 `0.2.8` 候选中，原生预设 `arm` 将 `eos.hardware.manipulator.device@v0.2` 绑定到 `arm-0`。RoboCasa 的 `right-arm` 预设提供归一化笛卡尔控制。

## 端口

命令发往所选设备，测量值和关联服务回复分别交付。

**`command`**。可选输入，`joint_position_command@v0.2`，`command`，RoboCasa `normalized_axes_command@v0.2`。\
发送关节目标（原生）或归一化笛卡尔轴（RoboCasa）。

**`pose`**。可选输入，`end_effector_pose_command@v0.1`，`command`。\
发送绝对或工具相对的末端目标。

**`mode`**。可选输入（RoboCasa），`control_mode_command@v0.2`。\
选择控制器模式。

**`observation`**。可选输出，`joint_state@v0.2`，`observation`，RoboCasa `pose_state@v0.2`。\
发布设备测量值。

**`end_effector_pose`**。可选输出，`pose_state@v0.2`，`observation`。\
发布与关节状态来自同一样本的末端位姿。

**`receipt`**。输出声明，`command_receipt@v0.2`，`event`。\
声明EOS 通过 Dispatcher 返回关联服务回复。该声明使用 `none` 传输和 `declaration` 交付。

可连线端口声明 `in_process` 传输、`event` 交付和 `required:false`。端口连线可选，但已提交消息中的必填字段不能省略。

原生 `pose` 输入使用 `end_effector_pose_command@v0.1`。其载荷与开发 HTTP 和 WebSocket 相同，支持 `robot_base` 下的绝对目标和相对于工具坐标系的变换。`end_effector_pose` 输出发布 `pose_state@v0.2`，与关节状态来自同一仿真采样。Dispatcher 部件绑定选择关节或位姿输入。

## 类型

示例用 Protobuf 文本格式展示载荷字段，序列化以所属契约为准。

**`command`**\
`joint_position_command@v0.2`，`isos`／`1.0`

| 字段 | 类型／单位 | 必填条件与含义 |
| --- | --- | --- |
| `joint_names` | 六个字符串／— | 必填，与所选 profile 的六关节名称和顺序完全一致，见示例。 |
| `position_rad` | 六个有限数值／rad | 必填，逐项对应的绝对目标角度；绝对值 ≤3.14，且符合场景关节限位。 |

命令指定关节绝对角度，不是角度增量或末端坐标；不接受速度、租期或 `mode` 字段。此接口不提供经过资格验证的关节速度保证。

所有输入字段无默认值，禁止额外字段。以下示例仅为 `command` 的 payload，运行身份等信息由 EOS 在外层提供。

```textproto
joint_names: ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint", "wrist_1_joint", "wrist_2_joint", "wrist_3_joint"]
position_rad: [0.1, -0.2, 0.1, 0.0, 0.0, 0.0]
```

RoboCasa，`normalized_axes_command@v0.2`，`isos`／`1.0`

必须提供示例中的全部轴和整数 `lease_ms`。轴值为 [−1, 1] 内的无量纲有限值。

```textproto
axes {
  dx: 0.2
  dy: 0
  dz: 0
  droll: 0
  dpitch: 0
  dyaw: 0
}
lease_ms: 100
```

**`pose`**\
`end_effector_pose_command@v0.1`，`isos`／`1.0`

`position_m` 包含三个有限分量，`orientation_quat_xyzw` 包含四个按 xyzw 排列的有限分量，四元数模长与 1 的差不得超过 0.001。`absolute` 目标必须指定 `frame_id: "robot_base"`。`relative` 变换省略 `frame_id`，使用工具坐标系。

```textproto
reference: "absolute"
frame_id: "robot_base"
position_m: [0.4, 0, 0.5]
orientation_quat_xyzw: [0, 0, 0, 1]
```

**`mode`**\
`control_mode_command@v0.2`，`isos`／`1.0`

载荷仅含一个字符串字段 `mode`。`"0"` 使机械臂目标跟随实际达到的位姿，`"1"` 使目标在底盘移动时跟随期望位姿。所选控制器须支持模式选择。

```textproto
mode: "0"
```

**`observation`**\
`joint_state@v0.2`，`eos`／`0.2`

以下字段均必填，无缺失默认值；数组按相同索引对应。

| 输出 payload 字段 | 类型／单位 | 原生含义 |
| --- | --- | --- |
| `sample` | 对象／— | 必填，来源采样信息，见下文。 |
| `joint_names` | 六个字符串／— | 必填，顺序与上文命令示例一致的关节名称。 |
| `position_rad` | 六个有限数值／rad | 必填，实测关节位置，不是请求目标的副本。 |
| `velocity_rad_s` | 六个有限数值／rad/s | 必填，相同顺序的实测关节速度。 |

`sample` 的结构如下：

| 字段 | 类型／单位 | 原生值或含义 |
| --- | --- | --- |
| `source_time_ns` | 非负整数／ns | 来源仿真时间，不是现实时间。 |
| `clock` | 字符串／— | `simulation`。 |
| `sequence` | 非负整数／— | 来源物理步序号；重复读取同一状态可能不变。 |
| `frame_id` | 字符串／— | `robot_base`。 |

以下为载荷示例值。

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 50
  frame_id: "robot_base"
}
joint_names: ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint", "wrist_1_joint", "wrist_2_joint", "wrist_3_joint"]
position_rad: [0.1, -0.2, 0.1, 0, 0, 0]
velocity_rad_s: [0, 0, 0, 0, 0, 0]
```

RoboCasa，`pose_state@v0.2`，`eos`／`0.2`

报告以米为单位的位置和按 xyzw 排列的单位四元数。

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 5
  frame_id: "robot_base"
}
position_m: [0.4, 0, 0.5]
orientation_xyzw: [0, 0, 0, 1]
```

**`end_effector_pose`**\
`pose_state@v0.2`，`eos`／`0.2`

在 `robot_base` 坐标系中报告实测末端位置及 xyzw 单位四元数。

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 5
  frame_id: "robot_base"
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

**`pose`**\
原生预设将 `position_m` 的欧氏范数上限设为 2 m，并受场景关节范围约束。即使载荷有效，若求解器找不到关节解，仍会返回 `unreachable`。

**`mode`**\
Dispatcher 在此输入与归一化轴输入之间选择一个进行绑定。

**`observation`**\
原生预设的准入上限为 50 Hz 和 65,536 字节。

**`end_effector_pose`**\
位姿与关节观测共用同一样本。

**`receipt`**\
宿主接收命令结果，Stop 使用独立的生命周期证明。

执行器端口使用 Dispatcher 服务。回执报告命令结果，通过观测验证实测状态，Stop 另行取证。匹配的服务拒绝会保留错误，载荷被提前拒绝或传输失败时，适配器不会产生成功回执。

RoboCasa 工作进程每代最多保留 4,096 个不同命令标识。原生服务每代的运动命令表上限为 65,536，Stop 使用独立表。达到上限后，服务在执行前拒绝新标识，完全相同的重试仍可返回保留结果。

### 设置与可用性

原生预设提供 `joint_positions` 和 `end_effector_pose`，设置 `movement.limits.max_joint_position_rad=3.14` 及 `max_end_effector_translation_m=2.0`，同时遵守场景关节范围。`joint_names` 的六关节顺序见命令示例。原生观测和绝对位姿目标使用 `robot_base`。RoboCasa 预设启用 `normalized_cartesian`，`max_velocity_lease_ms=1000`。预设读取健康状态的间隔为 `health_timing.poll_interval_ms=100`，超过 `stale_after_ms=500` 后视为过期。

节点无额外用户设置。适配器须提供 `service_instance:"native"`、`device_id:"arm-0"`；观测上限为 50 Hz、65,536 字节，不保证实际采样频率。控制须经 EOS Dispatcher 准入，格式错误、越界或服务不可用时不能成功执行。命令回执与 `observation` 分开；`command_result` 是宿主回调消息，不是可连线输出端口。Stop 是独立生命周期操作，缺失或部分停止证明仍为 `unknown`；回执不等于 Stop 证明。错误码和停止机制见[运行控制](../../../core/adapter_cn.md)。

`0.2.7` 及更早的精确包保留旧字段、元数据和 `state` 输出；`0.2.8` 图须明确选择 `observation`。本页不代表候选包已发布。

### RoboCasa 差异

类型 `eos.hardware.manipulator.normalized_cartesian@v0.2`，预设节点 `right-arm` 使用 `robocasa` 服务的 `robocasa/arm/right-arm`。

`command` 必须且只能包含 `axes:{dx,dy,dz,droll,dpitch,dyaw}` 和整数 `lease_ms`（1–1000，且不超过所选限制）。轴值用于缩放平移增量和轴角旋转向量分量。每条命令执行一个同步 Gym 步，归一化命令租期须覆盖实际步长。每个部件的 Dispatcher 选择 `command` 或 `mode` 中的一个硬件输入，不重复绑定。输出为所选控制器坐标系中的实测末端位置及单位 `xyzw` 四元数。预设使用 `robot_base`，发现图可使用 `robot_base` 或 `world`。样本使用工作进程的测量时钟，当前为 `simulation`。

## 参考位置

参见[分组声明](../../../../tools/node/eos/hardware/manipulator.py)。
