<a id="eos-机械臂节点"></a>
# hardware/manipulator 组

[接口目录](../../README_cn.md) · [运行控制](../../../core/adapter_cn.md) · [English](../../../../docs/node/eos/hardware/manipulator.md)

以下说明源码 `0.2.8` 候选的原生机械臂接口。节点类型为 `eos.hardware.manipulator.device@v0.2`；预设节点 `arm` 控制 `native` 服务中的 `arm-0` 设备。

<a id="native-interface-walkthrough"></a>
<a id="端口与数值"></a>
## 输入输出

| 方向 | 端口 | 数据类型 | 数据类别 | 契约所有者／版本 |
| --- | --- | --- | --- | --- |
| 输入 | `command` | `joint_position_command@v0.2` | `command` | `isos`／`1.0` |
| 输出 | `observation` | `joint_state@v0.2` | `observation` | `eos`／`0.2` |

两端口均声明 `in_process` 传输、`event` 交付和 `required:false`。端口连线可选，但已提交消息中的必填字段不能省略。

原生 `pose` 输入使用 `end_effector_pose_command@v0.1`。其载荷与开发 HTTP 和 WebSocket 相同，支持 `robot_base` 下的绝对目标和相对于工具坐标系的变换。`end_effector_pose` 输出发布 `pose_state@v0.2`，与关节状态来自同一仿真采样。Dispatcher 部件绑定选择关节或位姿输入。

RoboCasa 节点包含 `command: normalized_axes_command@v0.2`、`mode: control_mode_command@v0.2` 和 `observation: pose_state@v0.2`。命令要求恰好六个 `axes` 名称（`dx`、`dy`、`dz`、`droll`、`dpitch`、`dyaw`）、`[-1,1]` 内有限数值及 1–1000 且不超过所选限制的整数 `lease_ms`。这些是无量纲控制器输入。模式载荷恰好为 `{"mode":"0"}` 或 `{"mode":"1"}`。每条命令执行一个同步 Gym 步。归一化命令的租期必须覆盖实际控制步长，否则在运动前拒绝；这约束仿真时间，不承诺墙钟看门狗。观测报告 `robot_base` 中的末端位置和单位 `xyzw` 四元数，样本时间来自工作进程的测量时钟（当前为 `simulation`），不伪造关节状态。

## 输入 payload

| 字段 | 类型／单位 | 必填条件与含义 |
| --- | --- | --- |
| `joint_names` | 六个字符串／— | 必填，与所选 profile 的六关节名称和顺序完全一致，见示例。 |
| `position_rad` | 六个有限数值／rad | 必填，逐项对应的绝对目标角度；绝对值 ≤3.14，且符合场景关节限位。 |

命令指定关节绝对角度，不是角度增量或末端坐标；不接受速度、租期或 `mode` 字段。此接口不提供经过资格验证的关节速度保证。

所有输入字段无默认值，禁止额外字段。以下示例仅为 `command` 的 payload，运行身份等信息由 EOS 在外层提供。

<a id="命令载荷示例"></a>
```json
{
  "joint_names": [
    "shoulder_pan_joint",
    "shoulder_lift_joint",
    "elbow_joint",
    "wrist_1_joint",
    "wrist_2_joint",
    "wrist_3_joint"
  ],
  "position_rad": [
    0.1,
    -0.2,
    0.1,
    0.0,
    0.0,
    0.0
  ]
}
```

## 输出 payload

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

输出事件示例：`port` 是端口名，`payload` 是数据；示例数值不是输入命令必然产生的结果。

```json
{
  "port": "observation",
  "payload": {
    "sample": {
      "source_time_ns": 100000000,
      "clock": "simulation",
      "sequence": 50,
      "frame_id": "robot_base"
    },
    "joint_names": [
      "shoulder_pan_joint",
      "shoulder_lift_joint",
      "elbow_joint",
      "wrist_1_joint",
      "wrist_2_joint",
      "wrist_3_joint"
    ],
    "position_rad": [
      0.1,
      -0.2,
      0.1,
      0,
      0,
      0
    ],
    "velocity_rad_s": [
      0,
      0,
      0,
      0,
      0,
      0
    ]
  }
}
```

<a id="载体设置与可用性"></a>
<a id="准入生命周期与兼容性"></a>
## 使用限制

原生预设提供 `joint_positions` 和 `end_effector_pose`，设置 `movement.limits.max_joint_position_rad=3.14` 及 `max_end_effector_translation_m=2.0`，同时遵守场景关节范围。`joint_names` 的六关节顺序见命令示例，`frame_id` 为 `robot_base`。RoboCasa 预设启用 `normalized_cartesian`，`max_velocity_lease_ms=1000`。预设读取健康状态的间隔为 `health_timing.poll_interval_ms=100`，超过 `stale_after_ms=500` 后视为过期。

节点无额外用户设置。适配器须提供 `service_instance:"native"`、`device_id:"arm-0"`；观测上限为 50 Hz、65,536 字节，不保证实际采样频率。控制须经 EOS Dispatcher 准入，格式错误、越界或服务不可用时不能成功执行。命令回执与 `observation` 分开；`command_result` 是宿主回调消息，不是可连线输出端口。Stop 是独立生命周期操作，缺失或部分停止证明仍为 `unknown`；回执不等于 Stop 证明。错误码和停止机制见[运行控制](../../../core/adapter_cn.md)。

`0.2.7` 及更早的精确包保留旧字段、元数据和 `state` 输出；`0.2.8` 图须明确选择 `observation`。本页不代表候选包已发布。

## RoboCasa 差异

类型 `eos.hardware.manipulator.normalized_cartesian@v0.2`，预设节点 `right-arm` 使用 `robocasa` 服务的 `robocasa/arm/right-arm`。

| 方向 | 端口 | 数据类型 |
| --- | --- | --- |
| 输入 | `command` | `normalized_axes_command@v0.2` |
| 输入 | `mode` | `control_mode_command@v0.2` |
| 输出 | `observation` | `pose_state@v0.2` |

`command` 必须且只能包含 `axes:{dx,dy,dz,droll,dpitch,dyaw}` 和整数 `lease_ms`（1–1000，且不超过所选限制）。轴值为 `[-1,1]` 无量纲有限控制输入。`mode` payload 恰为 `{"mode":"0"}` 或 `{"mode":"1"}`。每条命令执行一个同步 Gym 步，归一化命令租期须覆盖实际步长。每个部件的 Dispatcher 选择 `command` 或 `mode` 中的一个硬件输入，不重复绑定。输出为 `robot_base` 中的末端位置及单位 `xyzw` 四元数，使用工作进程的测量时钟（当前为 `simulation`），不输出伪造的关节状态。

## 参考位置

[节点端口、设置与预设](../../../../tools/nodes.py) · [命令转换](../../../../src/plugin/node/command.cpp) · [观测组装](../../../../src/plugin/node/observation.cpp) · [服务行为与 Stop](../../../core/adapter_cn.md)
