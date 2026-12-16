# hardware/camera 组

[English](../../../../docs/node/eos/hardware/camera.md)，[画面输出实现](../../../../src/plugin/node/observation.cpp)

采集节点 `eos.hardware.camera.device@v0.2` 发布画面，独立控制节点 `eos.hardware.camera.control@v0.2` 接收旁观视角意图。原生预设选择 `cam-0`，RoboCasa 仅允许控制自由相机。

## 端口

画面输出可独立于控制连接。

**`control`**。控制节点的可选 Unix 套接字输入，`camera_control@v0.1`，`event`。\
获取、更新或释放旁观视角会话。

**`frame`**。采集节点的可选进程内输出，`image_frame@v0.2`，`image`。\
发布图像数据及样本元数据。

采集和控制可独立运行。组合使用时，两节点须选择同一已验证服务和设备。控制更新仅改变旁观视角并清除私有画面缓存，不触发渲染。

## 类型

示例用 Protobuf 文本格式展示载荷字段，序列化以所属契约为准。

**`control`**\
`camera_control@v0.1`，`isos`／`0.1`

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

```textproto
operation: "pose"
session_id: "camera_review"
sequence: 1
position: [2.0, 1.0, 1.5]
yaw_deg: -135
pitch_deg: -20
```

**`frame`**\
`image_frame@v0.2`，`eos`／`0.2`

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

示例中的图像数据已截短。

```textproto
sample {
  source_time_ns: 100000000
  sequence: 4
  clock: "simulation"
  frame_id: "cam-0"
}
width_px: 1280
height_px: 720
encoding: "jpeg"
data: "/9j/4AAQ"
```

## 限制与安全

Stop 使相机回调静止；整机运动须另行取得 Stop 证明。

**`control`**\
原生 `cam-0` 和 RoboCasa 自由旁观相机接受控制。EOS 相机所有者一次只准入一个会话，并检查序号与 Stop。视角更新不改变物理状态。

**`frame`**\
在 JPEG 模式下，RoboCasa 画面超过序列化载荷上限时，适配器对同一 RGB8 样本逐步降低 JPEG 质量并重新编码，分辨率和样本元数据保持一致。成功发布降质画面后，适配器在软件包日志中写入 `jpeg_quality_reduced` 警告，记录画面序号、请求质量和实际质量。每个相机实例每 30 秒最多记录一次。最低质量仍超限、输入画面无效或渲染不可用时，观测失败。原生 JPEG 超限时观测失败。

相机所有者通过控制通道返回关联的视角结果。`frame` 独立发布画面，不能用来确认视角命令。

### 设置与可用性

| 设置 | 类型／单位 | 默认值 | 合法范围／缺省行为 |
| --- | --- | --- | --- |
| `camera_width` | 整数／px | 1280 | 64–2048；保存的服务输入中必须显式提供。 |
| `camera_height` | 整数／px | 720 | 64–2048；保存的服务输入中必须显式提供。 |
| `frame_encoding` | 字符串／— | JPEG（`jpeg`） | RoboCasa 支持 `jpeg` 或 `rgb8`。原生相机要求 `jpeg`。 |
| `jpeg_quality` | 整数／— | 80 | 1–100；可选，缺失时使用默认值。 |
| `capture_frequency_hz` | 整数／Hz | 30 | 1–60；可选，缺失时使用默认值；原生观测准入仍受 profile 的 30 Hz 上限约束。 |

修改设置后重新 Apply 与 Run。相机预设使用注册上限约束完整序列化输出，原生为 12,582,912 字节，RoboCasa 为 20 MiB。硬件 profile 可选择更低的上限。设置频率不保证实际帧率；原生观测上限为 30 Hz。

预设使用 `mujoco-v2`，`adapter.settings.service_instance` 选择 `native` 或 `robocasa`，设备由 `device_id` 或图中的 `hardware_id` 解析。观测预设上限为 `observation.max_rate_hz=30`。预设读取健康状态的间隔为 `health_timing.poll_interval_ms=100`，超过 `stale_after_ms=500` 后视为过期。

服务或渲染不可用、数据格式错误或输出超限时观测失败。Stop 停止相机回调，不证明机器人已停止。

**托管 RoboCasa 采集。** 当前 v2 适配器在首次轮询时启动采集。等待期间可以成功返回而不输出帧。每次轮询最多交付一个已完成的帧，样本保留原始采样时间。参见[采集调度与停止](../../../core/adapter_cn.md#托管-robocasa-相机采集)。

### RoboCasa 差异

同一节点类型的预设设备如下。适配器使用所选编码，`sample.clock` 为 `simulation`。RGB8 模式按图像契约发布原始紧凑 RGB 字节，载荷超限时拒绝观测。JPEG 质量仅用于 JPEG 模式。

| 预设引用名 | 设备 ID | 用途 |
| --- | --- | --- |
| `left` | `robocasa/camera/agentview-left` | 左 agent 视角 |
| `right` | `robocasa/camera/agentview-right` | 右 agent 视角 |
| `wrist` | `robocasa/camera/eye-in-hand` | 手腕 agent 视角 |
| `free` | `robocasa/camera/free` | 自由旁观视角 |

智能体相机为只读。图像行从上到下。`sample.frame_id` 使用所配置的硬件 profile 坐标系，这些预设使用设备 ID。重复读取缓存画面不证明画面更新，序号递增只表示交付。图像不包含任务文本、奖励或成功真值。单节点设置不由共享包配置覆盖，采集或显示排查见[开始使用](../../../start_cn.md)。

构建插件后运行 `ctest --test-dir <build> --output-on-failure -R "eos-node-plugin-rgb|native-camera-size"`。两项检查均通过，包括 RoboCasa 在较低载荷预算下自动调低质量的恢复用例。

## 参考位置

参见[分组声明](../../../../tools/node/eos/hardware/camera.py)。运行控制见[适配器指南](../../../core/adapter_cn.md)。
