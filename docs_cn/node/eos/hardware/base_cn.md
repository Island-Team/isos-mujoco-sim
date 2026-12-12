<a id="eos-底盘节点"></a>
# hardware/base 组

[接口目录](../../README_cn.md) · [运行控制](../../../core/adapter_cn.md) · [English](../../../../docs/node/eos/hardware/base.md)

以下说明源码 `0.2.8` 候选的原生底盘接口。节点类型为 `eos.hardware.base.device@v0.2`；预设节点 `drive` 控制 `native` 服务中的 `base-0` 设备。

<a id="native-interface-walkthrough"></a>
<a id="端口与数值"></a>
## 输入输出

| 方向 | 端口 | 数据类型 | 数据类别 | 契约所有者／版本 |
| --- | --- | --- | --- | --- |
| 输入 | `command` | `base_twist_command@v0.2` | `command` | `isos`／`1.0` |
| 输出 | `observation` | `base_state@v0.2` | `observation` | `eos`／`0.2` |
| 输出 | `receipt` | `command_receipt@v0.2` | `event` | — |

回执端口仅声明关联服务回复的类型。

RoboCasa 适配器另提供使用 `base_twist_hold_command@v0.2` 的 `twist` 输入。命令坐标系为 `base_link`，位姿观测仍使用世界坐标系。已验证的 PandaOmron 控制器允许平面速度模长不超过 1 m/s，偏航角速度绝对值不超过 1.5 rad/s。工作进程在租约内跨步保持目标。省略租约时使用硬件默认的 1000 ms，并受所选运动限制约束。后续速度命令替换目标，零速度、租约到期或 Stop 清除目标。归一化底盘命令清除保持的速度目标，并执行一步。

可连线端口声明 `in_process` 传输、`event` 交付和 `required:false`。端口连线可选，但已提交消息中的必填字段不能省略。

## 输入 payload

| 字段 | 类型／单位 | 必填条件与含义 |
| --- | --- | --- |
| `frame_id` | 字符串／— | 必填 `base_link`，速度采用机体坐标系。 |
| `vx_m_s`、`vy_m_s` | 有限数值／m/s | 必填，X/Y 方向速度；向量模不超过 1.0。 |
| `yaw_rate_rad_s` | 有限数值／rad/s | 必填，偏航速率，绝对值不超过 1.5。 |
| `lease_ms` | 整数／ms | 必填，1–1000，命令有效期，按仿真时间计。 |

命令指定速度，不是目标位置。例如下例表示以 X 方向 0.2 m/s、偏航 0.05 rad/s 运行 100 ms 仿真时间。

所有输入字段无默认值，禁止额外字段。以下示例仅为 `command` 的 payload，运行身份等信息由 EOS 在外层提供。

<a id="命令载荷示例"></a>
```json
{
  "frame_id": "base_link",
  "vx_m_s": 0.2,
  "vy_m_s": 0.0,
  "yaw_rate_rad_s": 0.05,
  "lease_ms": 100
}
```

## 输出 payload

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

输出事件示例：`port` 是端口名，`payload` 是数据；示例数值不是输入命令必然产生的结果。

```json
{
  "port": "observation",
  "payload": {
    "sample": {
      "source_time_ns": 100000000,
      "clock": "simulation",
      "sequence": 50,
      "frame_id": "world"
    },
    "x_m": 0.1,
    "y_m": 0.0,
    "yaw_rad": 0.02,
    "vx_m_s": 0.2,
    "vy_m_s": 0.0,
    "yaw_rate_rad_s": 0.05
  }
}
```

命令采用 `base_link` 坐标系；观测位姿采用 `world`，其中线速度仍采用机体坐标系。租期按仿真时间到期，不是现实时间看门狗或 Stop 证明。

<a id="载体设置与可用性"></a>
<a id="准入生命周期与兼容性"></a>
## 使用限制

原生预设的 `movement.modes` 为 `body_velocity`，`movement.limits` 项为 `max_linear_m_s=1.0`、`max_angular_rad_s=1.5`、`max_velocity_lease_ms=1000`。原生命令使用 `base_link`，观测使用世界坐标。RoboCasa 预设启用 `normalized_axes`，租期上限同为 1000 ms。若接线 `twist`，为已经验证支持该模式的控制器显式启用 `body_velocity`，提供线速度和角速度上限，并将命令帧设为 `base_link`。预设读取健康状态的间隔为 `health_timing.poll_interval_ms=100`，超过 `stale_after_ms=500` 后视为过期。

节点无额外用户设置。适配器须提供 `service_instance:"native"`、`device_id:"base-0"`；观测上限为 50 Hz、65,536 字节，不保证实际采样频率。控制须经 EOS Dispatcher 准入，格式错误、越界或服务不可用时不能成功执行。命令回执与 `observation` 分开；`command_result` 是宿主回调消息，不是可连线输出端口。Stop 是独立生命周期操作，缺失或部分停止证明仍为 `unknown`；回执不等于 Stop 证明。错误码和停止机制见[运行控制](../../../core/adapter_cn.md)。

`0.2.7` 及更早的精确包保留旧字段、元数据和 `state` 输出；`0.2.8` 图须明确选择 `observation`。本页不代表候选包已发布。

## RoboCasa 差异

类型 `eos.hardware.base.normalized_axes@v0.2`，预设节点 `mobile` 使用 `robocasa` 服务的 `robocasa/base/mobile-base`。

| 方向 | 端口 | 数据类型 |
| --- | --- | --- |
| 输入 | `command` | `normalized_axes_command@v0.2` |
| 输入 | `twist` | `base_twist_hold_command@v0.2` |
| 输出 | `observation` | `pose_state@v0.2` |
| 输出（仅声明） | `receipt` | `command_receipt@v0.2` |

输入必须且只能包含 `axes:{x,y,yaw}` 和整数 `lease_ms`（1–1000，且不超过所选限制）。轴值为 `[-1,1]` 无量纲有限控制输入，不是米或弧度。每条命令执行一个同步 Gym 步，租期须覆盖实际控制步长。输出为世界坐标系位置和单位 `xyzw` 四元数，样本时间来自工作进程的测量时钟（当前为 `simulation`）；不伪造速度。


## 参考位置

[分组声明](../../../../tools/node/eos/hardware/base.py) · [命令转换](../../../../src/plugin/node/command.cpp) · [观测组装](../../../../src/plugin/node/observation.cpp) · [服务行为与 Stop](../../../core/adapter_cn.md)
