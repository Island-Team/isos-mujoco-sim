<a id="eos-夹爪节点"></a>
# hardware/gripper 组

[接口目录](../../README_cn.md) · [运行控制](../../../core/adapter_cn.md) · [English](../../../../docs/node/eos/hardware/gripper.md)

以下说明源码 `0.2.8` 候选的原生夹爪接口。节点类型为 `eos.hardware.gripper.binary@v0.2`；预设节点 `gripper` 控制 `native` 服务中的 `gripper-0` 设备。

<a id="native-interface-walkthrough"></a>
<a id="端口与数值"></a>
## 输入输出

| 方向 | 端口 | 数据类型 | 数据类别 | 契约所有者／版本 |
| --- | --- | --- | --- | --- |
| 输入 | `command` | `gripper_binary_command@v0.2` | `command` | `isos`／`1.0` |
| 输出 | `observation` | `gripper_state@v0.2` | `observation` | `eos`／`0.2` |
| 输出 | `receipt` | `command_receipt@v0.2` | `event` | — |

回执端口仅声明关联服务回复的类型。

可连线端口声明 `in_process` 传输、`event` 交付和 `required:false`。端口连线可选，但已提交消息中的必填字段不能省略。

## 输入 payload

| 字段 | 类型／单位 | 必填条件与含义 |
| --- | --- | --- |
| `action` | 字符串／— | 必填，`open` 张开或 `close` 闭合。 |

不接受 `close:true`、布尔类型的 `action`，也不提供力或目标百分比输入。

所有输入字段无默认值，禁止额外字段。以下示例仅为 `command` 的 payload，运行身份等信息由 EOS 在外层提供。

<a id="命令载荷示例"></a>
```json
{
  "action": "close"
}
```

## 输出 payload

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

输出事件示例：`port` 是端口名，`payload` 是数据；示例数值不是输入命令必然产生的结果。

```json
{
  "port": "observation",
  "payload": {
    "sample": {
      "source_time_ns": 100000000,
      "clock": "simulation",
      "sequence": 50,
      "frame_id": "gripper-0"
    },
    "channels": [
      {
        "name": "opening",
        "value": 42.0,
        "unit": "%"
      }
    ]
  }
}
```

原生输出虽名为 `opening`，不能将 100 理解为完全张开；该值也不证明抓取成功或表示标定力。

<a id="载体设置与可用性"></a>
<a id="准入生命周期与兼容性"></a>
## 使用限制

原生和 RoboCasa 预设均在 `movement.modes` 中声明 `binary`，`movement.limits` 为空。动作仅接受 `open` 或 `close`。预设读取健康状态的间隔为 `health_timing.poll_interval_ms=100`，超过 `stale_after_ms=500` 后视为过期。

节点无额外用户设置。适配器须提供 `service_instance:"native"`、`device_id:"gripper-0"`；观测上限为 50 Hz、65,536 字节，不保证实际采样频率。控制须经 EOS Dispatcher 准入，格式错误、越界或服务不可用时不能成功执行。命令回执与 `observation` 分开；`command_result` 是宿主回调消息，不是可连线输出端口。Stop 是独立生命周期操作，缺失或部分停止证明仍为 `unknown`；回执不等于 Stop 证明。错误码和停止机制见[运行控制](../../../core/adapter_cn.md)。

`0.2.7` 及更早的精确包保留旧字段、元数据和 `state` 输出；`0.2.8` 图须明确选择 `observation`。本页不代表候选包已发布。

## RoboCasa 差异

同一节点类型的预设节点 `hand` 使用 `robocasa` 服务的 `robocasa/gripper/right-gripper`，输入输出端口及 `action` 格式相同。观测通道为 `left_finger` 和 `right_finger`，值为米制滑动关节位置，样本时间来自工作进程的测量时钟（当前为 `simulation`）；不能当作原生夹爪百分比。


## 参考位置

[分组声明](../../../../tools/node/eos/hardware/gripper.py) · [命令转换](../../../../src/plugin/node/command.cpp) · [观测组装](../../../../src/plugin/node/observation.cpp) · [服务行为与 Stop](../../../core/adapter_cn.md)
