<a id="eos-相机节点"></a>
# hardware/camera 组

[接口目录](../../README_cn.md) · [设计](../../../core/adapter_cn.md) · [运行控制](../../../core/adapter_cn.md) · [English](../../../../docs/node/eos/hardware/camera.md)

`eos.hardware.camera.device@v0.2` 发布相机观测。原生预设提供一个 MuJoCo 自由旁观 JPEG 画面；当前 RoboCasa 预设提供三个 PandaOmron agent JPEG 画面及一个独立自由旁观画面。预设决定具体设备。类型声明 `jpeg` 和 `rgb8`，每个实例只声明实际提供的编码。

| 预设 / 节点引用 | 设备 ID | 画面 |
| --- | --- | --- |
| `robocasa/free` | `robocasa/camera/free` | 独立自由旁观 JPEG 视角 |
| `native/front` | `cam-0` | 所选 `pick-place` 或 `navigation` 场景的 JPEG |
| `robocasa/left` | `robocasa/camera/agentview-left` | JPEG 代理视角 |
| `robocasa/right` | `robocasa/camera/agentview-right` | JPEG 代理视角 |
| `robocasa/wrist` | `robocasa/camera/eye-in-hand` | JPEG 眼在手上视角 |

<a id="端口和画面"></a>
### 端口和画面

`cam-0` 是两个原生场景共用渲染器的稳定设备 ID，并非从 RoboCasa 相机名称推断而来。原生 MuJoCo 捕获画面并编码为 JPEG；独立的 RoboCasa Gym worker 从三台具名 agent 相机及一个独立自由相机提供原始 RGB8 数组。适配器在解码帧前按服务和准确设备绑定，因此原生场景或相机故障不会暗中改选 RoboCasa 相机，也不会改变其他节点的编码。

可选输入 `control: camera_control@v0.1` 接收旁观相机事件，使用 `in_process` carrier、event 交付及 `{owner:"isos",id:"camera_control@v0.1",version:"0.1"}` 合约。共享负载含 `operation`（`acquire`、`pose`、`release`）、`session_id`、`sequence` 和更新时的位姿字段，准确验证由 IsOS 数据类型拥有。图将 `isos.ui.control.camera` 经 `eos.interface.ingress.camera_control` 连接到此输入；EOS 相机服务准入按已选端点调用私有 `camera_control` 操作。此输入不经过执行器 Dispatcher，也不是普通 native-plugin 输入回调。只有经过能力探测的旁观设备接受控制，agent 相机拒绝控制。未连接此输入时仍只发布观测。EOS 请求观察，适配器通过进程内事件端口 `frame: image_frame@v0.2` 发出结果。负载含 `width_px`、`height_px`、`encoding`、base64 `data`，以及包含 `source_time_ns`、`sequence`、`clock`、`frame_id` 的 `sample`。适配器按相机实例生成 `sample.sequence`，从 1 开始，每次帧发布被接受后递增。它独立于模拟器命令或状态序号，因此重复捕获缓存的场景像素也有不同的交付序号；新的节点实例重新开始计数。该计数不证明场景内容发生变化。原生 `encoding:"jpeg"` 使用模拟时钟；RoboCasa `encoding:"jpeg"` 使用缓存测量的 simulation 时钟。所有 RoboCasa RGB 行均使用从上到下的图像原点，包括控制后立即刷新的旁观帧；物理观测与控制刷新保持一致方向。独立 worker 将 RGB8 数据交给适配器，适配器在发出节点帧前编码 JPEG。配置宽高各为 64–2048 px。原生尺寸来自所选相机渲染。画面不含任务文本、奖励或成功真值。

在 0.2.5 及之后的软件包中，每个相机节点通过 `settings.camera_width` 和 `settings.camera_height` 设置 64 到 2048 的整数像素数。两套预设均为 1280 × 720。IsOS 在 Run 时将原生 `cam-0` 的已选设置传给模拟器；EGL 视口和 JPEG 编码器使用该准确尺寸。四个 RoboCasa 相机可分别选择输出尺寸，其设置传给独立的 Gym 工作进程。没有 IsOS 设置的直接模拟器运行使用场景的离屏尺寸。

注册的 `frame` 输出声明图像数据类别和 30 Hz 预期源频率。每个当前相机通过可调 `settings.capture_frequency_hz` 声明默认 30 Hz，使 EOS 把采集帧送入来源池。服务或渲染较慢时，实际帧率可以低于该值。

对原生相机，`python3 tests/vision_rate.py <build>/eos-mujoco-sim <absolute-scene.xml>` 通过严格服务套接字测量 31 个不同的 1280 × 720 JPEG 捕获帧，并报告墙钟吞吐量与请求延迟。此隔离源测试不测量 EOS、IsOS 或浏览器的传输速率。RoboCasa 工作进程在场景推进前返回缓存观测；重复读取不能证明新鲜帧吞吐量。

典型输出画面，图像字节已缩短：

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

示例 `data` 仅用于说明字段。原生预设声明最高 30 帧/秒和 12,582,912 字节观察负载。每个 RoboCasa 相机注册能力上限为 30 帧/秒和 20 MiB（当前节点默认负载上限为 4 MiB）；worker 的原始 RGB8 套接字负载另有 12 MiB 上限。这些是准入和负载上限，不保证实际帧率。

<a id="就绪和失败"></a>
### 就绪和失败

已验证实例绑定 `service_instance` 和 `device_id`，不会回退到其他相机。EOS 检查服务健康后才公开 `frame`。原生严格健康检查包含实际渲染探测。尺寸无效、编码错误、字节数不符、EGL/JPEG 不可用、RoboCasa 图像缺失或服务退出时观察失败；适配器不伪造画面。相机 Stop 使回调静止，无执行器停止请求。帧格式和服务错误见[运行控制](../../../core/adapter_cn.md)。

## 载体、设置与可用性

所有端口使用 `in_process` 载体。适配器设置 `service_instance` 与 `device_id` 是必需字符串，必须匹配已验证包及所选设备，不会默认切换到其他服务。相机的尺寸、频率与限制见上文；执行器限值来自所选注册 profile。缺失设置、未知类型或不可用服务阻止准入或就绪。

当前 0.2.8 候选包声明宽高默认值 1280 × 720，保存的预设显式提供这两个必需服务输入。缺失设置在服务启动前被拒绝。

## 当前 0.2.8 相机节点设置

所有相机节点声明可调设置：`camera_width` 默认 1280、`camera_height` 默认 720（均为 64–2048 px 整数），`jpeg_quality` 默认 80（1–100 整数），`capture_frequency_hz` 默认 30（1–60 Hz 整数，实际速率仍受源上限约束）。预设使用同一声明默认值；修改节点后 Apply 并重新 Run 生效。宽高仍是保存配置中必须显式提供的服务输入。共享包配置不会覆盖单个相机。

原生 `cam-0` 使用 MuJoCo 自由旁观视角。RoboCasa 新增独立的 `robocasa/camera/free`，使用真实 `mjCAMERA_FREE`，不是重命名 agent 相机。发现结果以 `view_role:"spectator"` 标记自由相机，以 `view_role:"agent"` 标记其余三个相机。机器人组合图只将自由相机送入人类 Vision 页面；agent 相机经 Vision pool 供模型读取。调整尺寸、质量、采样频率不会改变执行器能力清单摘要；改变选中相机设备集合仍改变清单。旁观相机通过 EOS Monitor 准入路由支持交互位姿更新，固定 agent 相机仍为只读。参见[私有相机控制](../../../core/adapter_cn.md#virtual-camera-control)。RoboCasa JPEG 使用缓存测量的 simulation 时钟。

高级节点字段 `observation.max_payload_bytes` 的当前相机默认值为 4 MiB，可与分辨率、质量及下游 pool 预算一起调整。适配器遵循 EOS 注入的输出上限，在发布前拒绝过大的编码帧；注册负载描述符表示支持上限而不是节点分配量。
