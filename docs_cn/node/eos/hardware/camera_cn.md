<a id="eos-相机节点"></a>
# hardware/camera 组

[接口目录](../../README_cn.md) · [运行控制](../../../core/adapter_cn.md) · [English](../../../../docs/node/eos/hardware/camera.md)

相机输出所选仿真场景的画面。以下说明源码 `0.2.8` 候选：节点类型 `eos.hardware.camera.device@v0.2`，原生预设 `front` 使用 `native` 服务的 `cam-0` 设备，输出 JPEG。

<a id="native-interface-walkthrough"></a>
<a id="端口和画面"></a>
## 输入输出

| 方向 | 端口 | 数据类型 | 数据类别 | 契约所有者／版本 |
| --- | --- | --- | --- | --- |
| 输入 | `control` | `camera_control@v0.1` | `event` | `isos`／`0.1` |
| 输出 | `frame` | `image_frame@v0.2` | `image` | `eos`／`0.2` |

两端口均为 `in_process` 传输、`event` 交付，声明 `required:false`。`control` 可不连接；不控制视角时仍能输出画面。`control` 仅改变旁观视角，不控制机器人。

## 输入 payload

字段由 [IsOS 相机控制 schema](https://github.com/Island-Team/isos-p/blob/master/contract/schemas/node/camera_control.v0.1.schema.json) 定义，无默认值，禁止额外字段。

| 字段 | 类型／单位 | 必填条件与含义 |
| --- | --- | --- |
| `operation` | 字符串／— | 必填 `acquire`、`pose` 或 `release`，分别获取控制、更新视角或释放控制。 |
| `session_id` | 字符串／— | 必填，1–128 个字母、数字、`_` 或 `-`，标识控制会话。 |
| `sequence` | 整数／— | 必填，会话顺序值；此路线使用 0–9007199254740991 的整数。 |
| `position` | 三个数值／m | `pose` 时必填，世界坐标 `[x,y,z]`，各分量有限且在 ±1000 内。 |
| `yaw_deg` | 数值／度 | `pose` 时必填，节点 schema 范围为 −360～360；零朝向 +X，正值转向 +Y。 |
| `pitch_deg` | 数值／度 | `pose` 时必填，−89～89，正值朝上。 |

输入示例（仅 payload；该会话须先通过 `acquire` 获取控制，再发送 `pose`，用完发送 `release`）：

```json
{
  "operation": "pose",
  "session_id": "camera_review",
  "sequence": 1,
  "position": [
    2.0,
    1.0,
    1.5
  ],
  "yaw_deg": -135,
  "pitch_deg": -20
}
```

## 输出 payload

以下字段均必填；`sample` 是嵌套对象。

| 字段 | 类型／单位 | 原生输出含义 |
| --- | --- | --- |
| `width_px`、`height_px` | 正整数／px | 实际渲染宽高。 |
| `encoding` | 字符串／— | `jpeg`。 |
| `data` | 字符串／— | Base64 编码的 JPEG 字节；先解码 Base64，再解码 JPEG。 |
| `sample.source_time_ns` | 非负整数／ns | 来源仿真时间，不是主机现实时间戳。 |
| `sample.clock` | 字符串／— | `simulation`。 |
| `sample.sequence` | 非负整数／— | 新相机实例从 1 开始，发布被接受后递增；不是物理步数或像素变化计数。 |
| `sample.frame_id` | 字符串／— | 该原生输出为 `cam-0`。 |

输出事件示例：外层 `port` 指明输出端口，`payload` 是实际数据。`data` 已截短，不能解码成真实图片。

```json
{
  "port": "frame",
  "payload": {
    "sample": {
      "source_time_ns": 100000000,
      "sequence": 4,
      "clock": "simulation",
      "frame_id": "cam-0"
    },
    "width_px": 1280,
    "height_px": 720,
    "encoding": "jpeg",
    "data": "/9j/4AAQ"
  }
}
```

<a id="载体设置与可用性"></a>
<a id="当前-028-相机节点设置"></a>
## 设置与限制

| 设置 | 类型／单位 | 默认值 | 合法范围／缺省行为 |
| --- | --- | --- | --- |
| `camera_width` | 整数／px | 1280 | 64–2048；保存的服务输入中必须显式提供。 |
| `camera_height` | 整数／px | 720 | 64–2048；保存的服务输入中必须显式提供。 |
| `jpeg_quality` | 整数／— | 80 | 1–100；可选，缺失时使用默认值。 |
| `capture_frequency_hz` | 整数／Hz | 30 | 1–60；可选，缺失时使用默认值；原生观测准入仍受 profile 的 30 Hz 上限约束。 |

修改设置后重新 Apply 与 Run。当前相机预设的 `observation.max_payload_bytes` 默认 4 MiB，限制完整序列化输出；注册能力上限为原生 12,582,912 字节、RoboCasa 20 MiB，不是默认输出预算。设置频率不保证实际帧率；原生观测上限为 30 Hz。

预设使用 `mujoco-v2`，`adapter.settings.service_instance` 选择 `native` 或 `robocasa`，设备由 `device_id` 或图中的 `hardware_id` 解析。观测预设上限为 `observation.max_rate_hz=30`。预设读取健康状态的间隔为 `health_timing.poll_interval_ms=100`，超过 `stale_after_ms=500` 后视为过期。

<a id="就绪和失败"></a>
服务或渲染不可用、数据格式错误或输出超限时观测失败。Stop 停止相机回调，不证明机器人已停止。

## RoboCasa 差异

同一节点类型的预设设备如下，当前适配器均输出 JPEG，`sample.clock` 为 `simulation`。相机使用上述设置；原始 RGB8 到 JPEG 的内部转换不改变节点 payload。

| 预设引用名 | 设备 ID | 用途 |
| --- | --- | --- |
| `left` | `robocasa/camera/agentview-left` | 左 agent 视角 |
| `right` | `robocasa/camera/agentview-right` | 右 agent 视角 |
| `wrist` | `robocasa/camera/eye-in-hand` | 手腕 agent 视角 |
| `free` | `robocasa/camera/free` | 自由旁观视角 |

仅自由旁观相机接受 `control`；agent 相机只读。`sample.frame_id` 使用所选设备 ID；图像行从上到下。重复读取缓存画面不证明画面更新，序号递增只表示交付。图像不包含任务文本、奖励或成功真值。单节点设置不由共享包配置覆盖，采集或显示排查见[开始使用](../../../start_cn.md)。

## 参考位置

[分组声明](../../../../tools/node/eos/hardware/camera.py) · [payload 校验与输出组装](../../../../src/plugin/node/observation.cpp) · [服务行为与 Stop](../../../core/adapter_cn.md)
