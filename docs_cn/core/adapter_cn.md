# EOS 适配器与私有服务控制

[English](../../docs/core/adapter.md) · [Docs](../README_cn.md)

EOS 加载已验证的 C++20 `isos_node_v2` 适配器，将每个节点绑定到 IsOS 选择的服务和设备。IsOS 拥有服务配置、启动、输出捕获和子进程监督；EOS 拥有 Dispatcher 准入、设备健康与 Stop 证明。原生与 RoboCasa 端点相互隔离。[节点组](../node/README_cn.md)拥有端口和负载；下列章节拥有私有分帧、字段、错误及生命周期。

<a id="mujoco-持有的模拟器套接字契约"></a>
## MuJoCo 持有的模拟器套接字契约

v0.2.1 原生硬件扩展新增 `gripper_observe`（`opening_percent` 范围 `[0,100]`）及 `gripper_move`（`close:bool`、`command_id`、`generation_id`、`stop_epoch`）。托管 Stop 除 `base_stop`、`arm_stop` 外还分别报告 `gripper_stop`；三个结果均为 `stopped` 才能确认执行器停止。详见[完整硬件软件包契约](../package_cn.md)。线协议版本 `2.0.0` 和帧格式不变。

**所有权、标识与状态。** 本包拥有模拟器套接字协议；EOS 拥有客户端适配器和 Stop 判定，IsOS 拥有所选包服务的子进程监督。历史 EOS 进程启动见[变更记录](../changelog_cn.md)。现有线协议为 `2.0.0`，与包或图版本独立。模拟器已实现下述分帧 Unix 套接字和操作。R05 管理模式检查 `node` 设备身份、按 `command_id` 去重并返回稳定错误码。R06 `strict-stop-v1` 所有者实现通过独立设计与实现审查，经 [PR #21](https://github.com/Island-Team/isos-mujoco-sim/pull/21) 合并；限定范围的跨所有者回放通过，更完整的 R06 验收仍待完成。EOS 通过已验证包的 `mujoco-v2` 适配器作为唯一机器人侧调用方；EGIA、IsosUI 只调用 EOS。Benchmark RPC 独立且仅供评测器使用。旧 gRPC 模拟器套接字是保留的历史侧链，见[原生 RPC](native_cn.md)。

<a id="帧与通用字段"></a>
### 帧与通用字段

套接字位于私有运行目录，权限 `0600`。每帧为 `u32_le 元数据字节数 | u32_le 负载字节数 | UTF-8 JSON 元数据 | 二进制负载`；元数据为 `1..65536` 字节，负载为 `0..8388608` 字节。请求不带二进制负载。格式损坏或超限的帧可以直接断开。成功相机响应带 JPEG，其余响应无二进制负载。当前每个连接处理一个请求。严格模式保持帧格式，只增加语义验证。

**R05 管理模式：** IsOS 按包声明为所选已验证原生服务传入 `--managed-strict-socket`；人工编写的图没有模式开关。该标志要求 `--v2-socket`，并拒绝 `--socket` 与 `--benchmark-socket`：这个受管理子进程既不能提供历史 `eos.simulator.v1.SimulatorService` 执行器监听器，也不能提供 benchmark 重置/步进监听器；EOS Dispatcher 是唯一执行器路线。独立的可信评测器可在受管理部署之外直接启动模拟器。不带标志的直接启动保留现有 `2.0.0` 帧格式及忽略 `node`、`command_id` 的行为，也保留历史 gRPC 与 benchmark 套接字；它是旧套接字模式，不能满足已应用 IsOS 图的就绪条件。这是启动策略，不是新线协议身份。未来若不兼容地改动帧格式或直接启动默认行为，必须使用新协议身份。

严格模式的成功 `health` 响应包含 `features:["strict-socket-v1"]` 和 `accepted:true`；旧直接模式不包含 `strict-socket-v1`。相机健康还会尝试真实渲染；EGL 或 JPEG 渲染失败时返回不带该特性的 `device_unavailable`。EOS 必须核对版本、回显的请求 ID、`ok`、`accepted` 和精确特性，之后才能宣告后端或任何 MuJoCo 适配器就绪；仅连接成功不足以证明就绪。特性缺失、畸形或自相矛盾时拒绝就绪，IsOS 随后终止并回收未就绪服务子进程。所有严格校验和历史监听器关闭前，子进程不得公告此特性。

受管理子进程从包拥有的 P02 目录 `tools/catalog.py` 编译稳定设备 ID 与场景支持表，再与已加载 MuJoCo 模型的 profile 核对。模型提供六个命名关节的范围。IsOS 传入已验证场景路径，EOS 核对已应用图选中的设备映射；子进程不能仅凭套接字请求推断图路径。

| 字段 | 类型／单位 | 用途与所有者 | 默认／验证／兼容 |
| --- | --- | --- | --- |
| `version` | 字符串 | 每次请求/响应的模拟器线协议标识 | 必填 `"2.0.0"`；其他值拒绝，现有调用方继续使用此 ID。 |
| `id` | 非空字符串／— | 调用方关联 ID，响应回显 | 必填；严格模式接受 1..128 个 UTF-8 字节，与 EOS Dispatcher ID 一致；旧直接模式保留现有非空字符串行为。 |
| `node` | 非空字符串／模拟器设备 ID | EOS 适配器发送 `adapter.settings.simulator_node`（`cam-0`、`base-0` 或 `arm-0`） | 旧直接模式忽略；严格模式要求精确匹配所选场景已验证目录中的设备 ID 与操作类别。EOS 发送前另行核对图节点、类别、所选场景和包锁定。 |
| `op` | 枚举字符串 | 请求操作 | 必填；下表列出有效值，未知操作报错。 |
| `command_id` | 非空字符串／— | 运动与停止的 Dispatcher 准入标识 | 旧直接模式忽略；严格模式要求运动/停止提供 1..128 个 UTF-8 字节，与 EOS Dispatcher ID 一致，按节点去重；健康、观察、拍摄不带此字段。旧直接模式继续忽略。 |
| `ok` | 布尔 | 响应成功状态 | 模拟器返回；false 时包含 `error.message`。 |
| `error.message` | 字符串 | 人可读失败原因 | `ok:false` 时出现；严格模式增加稳定的 `error.code`，旧读取方仍可读 message。 |
| `error.code` | 字符串枚举／— | 严格模式稳定失败标识 | 有界请求成功解析而返回 `ok:false` 时新增；值与优先顺序见下文。旧读取方仍可使用 `error.message`。 |
| `features` | 字符串数组／— | 健康能力证明 | 严格模式成功 `health` 包含必需成员 `strict-socket-v1`，未来可附加其他特性；旧模式不包含它。EOS 必须精确匹配该成员。 |
| `timestamp_ns` | 有限数／模拟纳秒 | 快照或画面时间 | 响应字段；当前用 JSON 数字，读取方不能假设超过安全范围仍精确。 |
| `sequence` | 非负数／物理步数 | 快照顺序 | 响应字段；同一次模拟器运行中不递减。 |
| `accepted` | 布尔 | 操作级准入/结果 | 健康、运动和停止响应；若 `ok:false`，以失败为准。 |

所有运动输入必须是解析后有限的 JSON 数字。严格模式底盘输入在引擎当前范围内：`linear_x_m_s`、`linear_y_m_s` 为 `[-1,1]`，`angular_z_rad_s` 为 `[-1.5,1.5]`，`valid_for_ms` 为 `(0,5000]`；场景可以进一步收紧。机械臂每个元素必须处于加载模型的对应关节范围内。EOS 调用前检查图身份、设置、设备类别、边界、期限及 Dispatcher 准入；模拟器再次检查实际场景能力。旧读取方忽略新增可选响应字段。严格模式错误形如 `{"ok":false,"error":{"code":"unsupported_operation","message":"unsupported operation"}}`；旧读取方仍使用 `error.message`。

严格校验顺序为：帧界限/JSON 解析、线协议版本和有界 `id`、已知 `op`、精确 `node` 与类别、必需的 `command_id`、有类型有限数字与场景限制，最后是幂等表和引擎下发。第一处失败决定稳定错误码：`invalid_request`、`unsupported_version`、`unsupported_operation`、`node_mismatch`、`invalid_command_id`、`invalid_movement`、`out_of_range`、`command_id_conflict`、`command_in_progress`、`command_capacity` 或 `device_unavailable`。畸形、截断或超限的帧可直接断开，因为其 `id` 不可信。`ok:false` 始终优先于 `accepted`，不代表物理完成。有界响应回显已解析的请求 `id`，无二进制负载。

严格模式中的运动与 `stop` 在调用引擎前原子保留 `(node,command_id)`。指纹由操作名与规范化有类型值构成：解析为相等 `f64` 值的不同 JSON 数字写法视为相同，包括 `-0` 与 `0`；数组次序有意义。请求 `id` 只用于传输关联，不属于指纹。相同重发仅更换回显的请求 `id`，保留原操作结果的 `timestamp_ns` 与 `sequence`，不再次下发；同一有效键搭配不同指纹返回 `command_id_conflict`。并发相同重发可在有界期限内等待原请求，或返回 `command_in_progress`，绝不执行两次。已下发但结果不明时，存为不确定状态，绝不报告准入成功。每个键、指纹和终态/不确定结果均保留到子进程代际结束；不能通过按时过期或驱逐使同一子进程内的重发再次执行。运动表上限 65,536 条，另为停止表保留 4,096 条，使运动表已满不能占用停止容量。容量耗尽时下发前返回 `command_capacity` 并报告可处理故障；停止表也耗尽时拒绝新停止身份，EOS 须记录停止结果未知，并按 R06 升级处理。进程内去重不能取代 EOS 持久 Dispatcher 日志：子进程重启后，EOS 绝不自动重试结果不确定的已下发命令。

<a id="操作"></a>
### 操作

隔离的 RoboCasa 工作进程使用另一条私有套接字，帧头同为八字节长度。其相机 `observe` 回复包含 `width_px`、`height_px` 元数据，以及恰好 `width_px × height_px × 3` 字节的 RGB8 负载（各维度 64–2048 像素）；其他 RoboCasa 观测仍使用 JSON 元数据。下表描述原生 MuJoCo 严格套接字，其 `camera_capture` 负载为 JPEG。

| `op` | 额外请求字段（类型／单位） | 成功字段（类型／单位） | 验证与效果 |
| --- | --- | --- | --- |
| `health` | 无 | `accepted:bool`；严格模式另有 `features:["strict-socket-v1"]` | 报告引擎可用性；严格模式核对 `node` 是所选场景可用设备。EOS 发布就绪前探测每个已声明设备。 |
| `camera_capture` | 无 | `format:"jpeg"`、`rgb_length:u32` 字节、`depth_available:false`、`width_px:u32`、`height_px:u32`、JPEG 负载 | 帧长度等于 `rgb_length`；严格模式验证相机节点与有界尺寸。 |
| `base_observe` | 无 | `position_m:[f64;2]` m、`linear_velocity_m_s:[f64;2]` m/s、`yaw_rad:f64` rad、`angular_velocity_rad_s:f64` rad/s | 严格模式验证底盘节点；数值来自一致的引擎快照。 |
| `base_move` | `linear_x_m_s:f64` m/s、`linear_y_m_s:f64` m/s、`angular_z_rad_s:f64` rad/s、`valid_for_ms:f64` ms、`command_id:string` | `accepted:bool` | `valid_for_ms` 在 `(0,5000]`；受场景限制，租期后底盘停止。严格模式按 ID 去重。 |
| `manipulator_observe` | 无 | `joint_positions_rad:[f64;6]` rad、`joint_velocities_rad_s:[f64;6]` rad/s、`end_position_m:[f64;3]` m、`end_orientation_xyzw:[f64;4]` 单位四元数 | 严格模式验证机械臂节点；方向顺序为 x,y,z,w。 |
| `manipulator_move` | `joint_positions_rad:[f64;6]` rad、`command_id:string` | `accepted:bool` | 恰好六个有限目标且在场景边界内；严格模式按 ID 去重。 |
| `stop` | `command_id:string` | `accepted:bool` | 严格模式接受 `node` 为所选场景目录中的底盘或机械臂设备 ID（当前为 `base-0` 或 `arm-0`），并执行现有整机底盘与机械臂停止。R05 对此请求去重；`accepted` 只表示当前引擎调用结果，不是分别完成的物理确认。R06 管理模式的伴随通道提供专用停止入口、有界中断及底盘/机械臂各自证明。 |

严格模式健康证明元数据示例（每段前都要有二进制帧头）：

```json
{
  "version": "2.0.0",
  "id": "req-health-1",
  "node": "base-0",
  "op": "health"
}
```

```json
{
  "version": "2.0.0",
  "id": "req-health-1",
  "ok": true,
  "accepted": true,
  "features": [
    "strict-socket-v1"
  ],
  "timestamp_ns": 100000000,
  "sequence": 50
}
```

底盘请求及成功元数据示例：

```json
{
  "version": "2.0.0",
  "id": "req-17",
  "node": "base-0",
  "op": "base_move",
  "command_id": "cmd-17",
  "linear_x_m_s": 0.2,
  "linear_y_m_s": 0.0,
  "angular_z_rad_s": 0.0,
  "valid_for_ms": 200.0
}
```

```json
{
  "version": "2.0.0",
  "id": "req-17",
  "ok": true,
  "accepted": true,
  "timestamp_ns": 100000000,
  "sequence": 50
}
```

目标归属失败示例（受管理严格模式会检查 `node`）：

```json
{
  "version": "2.0.0",
  "id": "req-17",
  "ok": false,
  "error": {
    "code": "node_mismatch",
    "message": "node is not the declared base device"
  },
  "timestamp_ns": 100000000,
  "sequence": 50
}
```

<a id="生命周期与故障"></a>
### 生命周期与故障

IsOS 使用已验证的场景和私有套接字启动所选服务，EOS 对每个声明设备等待严格健康检查通过，再使适配器可供观察。场景缺失、协议不兼容、帧损坏、相机不可用或断线都会使适配器不可用；EOS 不编造观察值。已合并的 R06 伴随通道提供有界物理停止证明；EOS 负责关闭准入和终态回执判定，IsOS 在所有者 Stop 处理后终止并回收所选服务子进程。限定范围的跨所有者回放证明两个场景的确认停止，并将停止套接字丢失及子进程崩溃归类为未知；更完整的 R06 故障验收仍待完成。模拟器正常退出时移除套接字。同一 `command_id` 的相同传输重发取得旧结果，不重复运动。EOS 不自动重放结果不确定的已下发命令；它要从新状态核对，或要求一次明确授权的新准入。同一 ID 搭配冲突负载时报错。

<a id="r06-受管理停止契约"></a>
### R06 受管理停止契约

本节只扩展 `--managed-strict-socket`。线协议仍为 `2.0.0`；帧格式、操作名、直接启动行为及 R05 的 `(node,command_id)` 全代际保留不变。受管理子进程在现有 `--v2-socket` 路径后追加 ASCII 字面后缀 `.stop`，得到仅所有者可访问的停止套接字；图和启动参数均不新增套接字字段。两个路径须连 NUL 终止符一起符合 `sockaddr_un.sun_path`：主套接字路径最多 102 字节，才能使 `.stop` 后缀及终止符放入 108 字节。路径过长时以 `socket_path_too_long` 启动失败；任一路径绑定或权限设置失败时，启动也须失败并清理两个自有套接字文件。两者均在既有私有运行目录中使用 `0600`；EOS 推导同一路径，仅在直接子进程回收后清理旧的自有文件。直接启动不创建伴随停止套接字。

停止套接字有独立的监听器／分类器，只接受原有分帧 `health` 与 `stop` 操作；其他已解析操作在引擎下发前返回 `unsupported_operation`。该套接字上的 `health` 校验精确的底盘或机械臂场景设备 ID，并且仅在停止通道、引擎写入屏障、底盘／机械臂分别确认和取消路径全部启用时，返回 `ok:true,accepted:true,features:["strict-socket-v1","strict-stop-v1"]`。主套接字上的执行器健康响应只有在伴随监听器就绪后才增加 `strict-stop-v1` 成员。两个健康路径都返回本子进程相同的全新 `generation_id`；无法取得 128 个随机位时，受管理启动在公告特性前失败。EOS 在公开运动能力或终态停止屏障前，须检查每个已声明执行器的两个特性、探测停止套接字并比较代际 ID。仅有 `strict-socket-v1` 仍足以证明 R05 只读就绪。该特性证明可用能力，不代表之后某次停止成功。

严格模式的 `stop` 仍是整机请求，即使 `node` 为 `base-0` 或 `arm-0`；`node` 仍是 R05 去重键的一部分。新准入的停止屏蔽本子进程代际中所有先前运动。主套接字为 R05 兼容仍接受 `stop`，但当普通入口槽全部占用时，只有伴随套接字上的停止具有 R06 入口保证；EOS 必须使用伴随路径。受管理 `base_move`、`manipulator_move` 请求增加两个必填前提字段：当前 `generation_id` 和 `stop_epoch`。前者来自健康响应，是每个子进程新的随机 128 位身份，用精确 32 位小写十六进制 ASCII 编码。缺失或不匹配代际在日志预留与引擎下发前返回 `stale_generation`。后者是非空规范 ASCII 十进制字符串，无符号及前导零，初始值例外为 `"0"`；缺失或畸形 epoch 返回 `stop_fenced`。EOS 缓存健康代际，在新子进程内从 epoch `"0"` 开始，只在停止完整证明后更新。伴随套接字的 `stop` 请求也须携带当前代际 ID，防止上代延迟请求影响新子进程。R05 兼容的主套接字 `stop` 接受缺失代际 ID，保留既有日志语义；EOS 不用它执行 R06。直接启动和只读操作忽略新请求字段。停止响应增加下列字段；通过校验且成功在停止日志中预留的请求必须返回，包括部分／未知结果及相同请求的已存储重发；损坏请求或预留前拒绝不带这些字段。

| 字段 | 类型／单位 | 用途与校验 |
| --- | --- | --- |
| `base_stop` | 枚举字符串／— | 只能是 `"stopped"` 或 `"unknown"`；`stopped` 表示底盘租期已失效、零驱动和当前位置保持目标已在一个引擎步提交，屏障之前的运动之后不能再写底盘目标。仅有命令接受回执不够。 |
| `arm_stop` | 枚举字符串／— | 只能是 `"stopped"` 或 `"unknown"`；`stopped` 表示六轴目标已替换为观察到的保持位置，屏障之前的运动之后不能再写机械臂目标。这证明终态命令保持，不保证残余物理速度在数学上为零。 |
| `generation_id` | 32 位小写十六进制 ASCII 字符／子进程身份 | 每个受管理子进程全新随机 128 位值，由主套接字和伴随套接字的 `health` 及严格停止结果返回。受管理运动和伴随停止请求须携带精确当前值。它是身份检查，不是授权密钥或图修订。缺失／错误值在下发前返回 `stale_generation`。 |
| `stop_epoch` | 非空十进制字符串／子进程内代际计数 | 单调递增的引擎屏障标识，首次停止前为 `"0"`，第一次准入停止为 `"1"`；同一子进程内不得复用。只允许 ASCII 数字，无符号与前导零，`"0"` 例外。受管理运动请求须携带当前值作为前提；停止响应返回新值，相同重发返回原值。它用于关联证据，不是图修订或跨进程序号。 |

受管理运动及伴随停止请求示例（每段仍有原来的帧头）：

```json
{
  "version": "2.0.0",
  "id": "move-req-1",
  "node": "base-0",
  "op": "base_move",
  "command_id": "cmd-1",
  "generation_id": "00112233445566778899aabbccddeeff",
  "stop_epoch": "0",
  "linear_x_m_s": 0.2,
  "linear_y_m_s": 0.0,
  "angular_z_rad_s": 0.0,
  "valid_for_ms": 200.0
}
```

```json
{
  "version": "2.0.0",
  "id": "stop-req-1",
  "node": "base-0",
  "op": "stop",
  "command_id": "stop-cmd-1",
  "generation_id": "00112233445566778899aabbccddeeff"
}
```

只有 `base_stop` 与 `arm_stop` 都是 `"stopped"`，才返回 `ok:true,accepted:true`。任一是 `"unknown"` 时，返回 `ok:false,accepted:false,error.code:"stop_outcome_unknown"`，同时保留分别得到的证明和屏障标识。超时、引擎故障、断连或崩溃都可能使任一结果未知；没有响应时，EOS 必须视两者均未知，无论子进程实际状态如何。预留前拒绝沿用 R05 校验／容量错误码，没有停止证明。已下发但被取消的运动返回 `ok:false,accepted:false,error.code:"command_interrupted"`；日志保留该失败结果，相同重发返回原结果。`command_interrupted` 本身不是停止证明。`stop_outcome_unknown`、`command_interrupted`、`stop_fenced` 与 `stale_generation` 是严格模式的新增稳定错误码，直接启动错误不变。停止响应的既有 `timestamp_ns` 与 `sequence` 必须在保持目标提交**之后**采样；相同重发除传输 `id` 外，所有结果字段均不变。

**R05 重发优先顺序：** 常规请求、版本、节点、有类型数值、代际及规范 epoch 语法验证后，服务从操作名、规范化有类型值**及请求中的 `stop_epoch`**计算运动指纹。在与日志键预留、停止屏障递增共用的同步边界内，先查询既有 `(node,command_id)`。相同键与指纹即使在当前 epoch 已增加后，仍返回已存储的终态或不确定结果；进行中的相同重发返回 `command_in_progress`，负载或 epoch 改变则返回 `command_id_conflict`。重发绝不再次下发。仅对**新键**比较当前 epoch；旧值返回 `stop_fenced`，当前值才可预留并进入引擎写入复核。这样在拒绝延迟新命令的同时保留 R05 相同重发及冲突语义。错误的子进程代际即使重启后数字 epoch 一样，也先返回 `stale_generation`。EOS 仍不得自动重发结果不确定的已下发命令。

停止通道从完整有效停止帧读入起，以单调时钟计算 **1000 ms** 截止，届时必须提交底盘／机械臂证明或返回 `stop_outcome_unknown`。每条连接从 accept 起，读取帧头和元数据最多 **250 ms**，包括服务端队列中的等待时间；已接受连接把接受时刻和绝对截止时间一同传给工作线程。主监听器有最多 32 个普通工作槽及 8 个入口槽；**全部八个都被部分帧占用，也不能占用伴随停止监听器**。伴随监听器有三个专属停止入口工作线程、仅所有者可访问的待连接队列、按先进先出顺序分配工作线程、相同的每连接 250 ms 读取期限，以及一个预留停止执行槽。若此前恰有两个部分帧占用入口，且没有其他排队者，第三个工作线程可在有效停止已连接后的自身 **250 ms** 入口期限内完成分类，满足公布的 **500 ms** 分类上界。若三个较早的部分帧占满入口，后续排队帧可能在分类前过期；EOS 此时将停止视为未知。只有读完完整有效停止帧后，1000 ms 执行预算才开始。若连接本身失败，或仅所有者可访问的待连接队列被其他客户占满，EOS 外层连接期限到期，停止结果为未知。普通工作不能占用伴随槽。停止执行器在调度有效停止前不能等待普通运动或相机工作线程。普通工作超额须在引擎下发前拒绝或断开。运动日志容量不能占用停止日志容量。EOS 自身还须对连接、完整帧读写和子进程终止设置外层期限；经审查的 EOS 设计为物理伴随请求预留三秒。固定执行线程可能在 1000 ms 响应期限后完成引擎操作；超时或部分结果仍保留为 `stop_outcome_unknown`，即使之后引擎操作成功，本代子进程的新运动仍被禁止。伴随健康检查从缓存读取身份与特性，不获取引擎互斥锁。停止预留时会取消活动旧 JPEG 流；成功停止须等待其发布闸门，而期限内仍阻塞的流使停止结果为未知。任何超时不得解释为成功停止。

停止通道预留有效请求时，递增引擎 `stop_epoch`，关闭旧运动写入门。每个运动携带请求中的 `stop_epoch`；引擎在与底盘驱动或机械臂目标写入共用的短命令状态锁内，把它与当前 epoch 比对。停止通道先递增 epoch 并使两个运动租期失效，再采样并保持两个设备。屏障前已解析或排队、但之后才到达引擎的运动不能写目标：日志已预留则返回并保留 `command_interrupted`，**新键**在预留前拒绝则返回 `stop_fenced`。停止确认后才到达的延迟**新帧**也带旧令牌，必须返回 `stop_fenced`；相同旧键的重发按上面的 R05 规则返回原日志结果。若运动先进入短写入段，停止等待它退出，随后覆盖目标；覆盖后才能确认。成功停止后，不得出现屏障前延迟写入。EOS 在非锁存控制停止后明确准入的新运动携带已证明的新令牌，可以执行；紧急关闭时由 EOS 关闭新准入。套接字只有所有者可用，自身不授予执行器权限。

相机在短命令状态锁内取得有界、不可变的场景／数据快照，随后在独立有界工作线程与渲染上下文中渲染，不占用该锁。停止取消排队拍摄，并屏蔽进行中拍摄的负载发布。如果 EGL/JPEG 无法中断，停止仍须到达引擎；拍摄可报 `device_unavailable` 或断开，EOS 在外层期限后强制回收子进程。子进程不得让仍可访问已销毁模型／数据的工作线程脱离管理。受管理子进程 GUI 不可用时须启动失败、清理套接字且不公告 `strict-stop-v1`。子进程崩溃、引擎卡住或停止日志满时，EOS 记录未知停止；IsOS/EOS 保留可见故障事件，不宣称完成安全停止。

成功停止响应元数据示例（仍有原来的帧头）：

```json
{
  "version": "2.0.0",
  "id": "stop-req-1",
  "ok": true,
  "accepted": true,
  "base_stop": "stopped",
  "arm_stop": "stopped",
  "generation_id": "00112233445566778899aabbccddeeff",
  "stop_epoch": "1",
  "timestamp_ns": 100000000,
  "sequence": 50
}
```

部分证明示例；EOS 判定整体结果为未知，IsOS 仍须在有界升级后终止并回收服务子进程：

```json
{
  "version": "2.0.0",
  "id": "stop-req-2",
  "ok": false,
  "accepted": false,
  "base_stop": "stopped",
  "arm_stop": "unknown",
  "generation_id": "00112233445566778899aabbccddeeff",
  "stop_epoch": "2",
  "error": {
    "code": "stop_outcome_unknown",
    "message": "arm stop outcome unknown"
  },
  "timestamp_ns": 102000000,
  "sequence": 51
}
```

<a id="硬件服务运行控制"></a>
### 硬件服务运行控制

`0.2.8` 适配器边界使用标准硬件 `command`、`mode`、`observation` 及相机 `frame` 端口。EOS 接收私有 `command_result` 应答。匹配请求的结构化服务拒绝包含 `accepted:false`、`status:"failed"` 和服务错误。EOS 对结果分类并生成回执。传输失败或应答无效或与请求不匹配时，回调失败。适配器在调用服务前拒绝缺失、未知或无效的标准载荷字段，再将获准载荷映射为设备私有线路字段。截至 `0.2.7` 的精确软件包版本保留旧 `state` 输出及宽容的私有载荷字段提取。服务仍按设备、模式及有效数值去重；这些路径均不能绕过 EOS Dispatcher 准入。

原生预设提供 `cam-0`、`base-0`、`arm-0` 和 `gripper-0`。严格套接字支持 JPEG 图像、SI 单位底盘状态与速度命令、六关节状态与位置命令、夹爪开度与开合命令、带代际隔离的命令，以及分别报告底盘、机械臂和夹爪结果的全机器人停止证明。夹爪观测包含以百分比为单位、名为 `opening` 的通道。场景为 `pick-place` 或 `navigation`；路径由软件包已验证的场景资源提供。

RoboCasa 工作进程的私有 `observe` 回复在元数据中携带 `width_px` 和 `height_px`，套接字负载恰好包含 `width_px × height_px × 3` 字节的 RGB8 数据。元数据仍限制为 64 KiB，负载限制为 12 MiB。状态观测继续使用 JSON `values` 回复。插件在发送图中的类型化帧前验证准确尺寸和字节数。

RoboCasa 预设选择三路 agent 相机、独立自由旁观相机、移动底盘、右臂、右夹爪和躯干。托管原始环境使用 `BodyHardware` 发现，绕过上游固定 Gym 字段转换器；支持的控制器和忽略策略见[全身发现](robocasa_cn.md)。Python 仍在 IsOS 子进程内，禁止字节码写入。观测时间戳保留最近成功 reset/step 的 `simulation` 时钟（`sim.data.time` 纳秒）；暂停世界保留测量时间，交付时间/接收新鲜度另行处理。没有 clock 的旧私有回复仍按 `monotonic` 解码。底盘位姿为世界坐标；机械臂采用真实控制器的 base/world 坐标系，site 四元数为 `xyzw`。夹爪和躯干回复实测 `channels:[{name,value,unit}]`，移动关节为 `m`、转动关节为 `rad`；保留 JSON `values` 用于适配器转换。Stop 清空待执行运动与模式，至多执行 24 个中性步，要求受控机器人关节位置连续两步变化不超过 `1e-4`。Stop 在等待关节稳定时只推进物理仿真，跳过相机帧采集。选定执行器共享缓存证明，失败或不稳定保持 `unknown`。硬件边界不暴露基准奖励或成功真值。

私有只读 `manifest` 返回真实机器人/控制器/部件元数据、缩放、关节轴/类型、完整观测可用性与有界忽略警告。`health.manifest_digest` 为规范 JSON（键排序、紧凑分隔）SHA-256；生成适配器通过 `robot_manifest_digest` 固定，readiness 拒绝不同元数据。选定相机集合参与摘要，改变后须重新生成。OSC 的 `droll/dpitch/dyaw` 是缩放后的轴角向量分量，不是绝对欧拉角目标；manifest 和生成控制说明明确物理输出米/弧度。每个 worker 代际至多保留 4096 个唯一动作身份；容量满后在动作前拒绝新身份，已有相同重试保持幂等。

对于归一化 RoboCasa 运动，`0.2.8` 插件将 `lease_ms` 作为可选私有命令字段转发。存在时，该字段须为非布尔的 1–1000 ms 整数，且覆盖所选环境以仿真时间计的一个实际 Gym 控制步长。租期过短或无法取得步长时，在排队控制或推进物理之前拒绝。租期纳入去重指纹，因此在同一命令 ID 下改变租期会冲突。一条获准命令恰好推进一个步长，位于该仿真时间租期内；不承诺墙钟看门狗。缺少此字段的旧请求保留原有行为。

RoboCasa 各执行器的回执均包含命令 ID、是否接受以及命令状态。校验失败时返回与原请求关联的错误。若控制入队后仿真步进失败，工作进程会保留该命令 ID 的不确定结果，并拒绝新的运动。

<a id="virtual-camera-control"></a>
## 虚拟相机控制


未发布的 0.2.8 候选仅在原生 `cam-0` 和 RoboCasa `robocasa/camera/free` 的设备级 `health` 中声明 `virtual-camera-control-v1`。图显式将 IsOS 相机控制节点经 EOS 相机控制 ingress 连接到软件包相机的 `control` 输入。EOS 根据已应用图解析准确的相机服务端点，负责浏览器会话准入、独占控制、序号隔离和释放。专用相机服务 owner 处理声明的事件输入，不交给执行器 Dispatcher 或通用 native-plugin 回调。私有路由只改变旁观渲染，不准入机器人命令或推进物理。Agent 相机不声明此特性。

请求沿用已有帧协议，携带 `version:"2.0.0"`、`id`、`node`、`op:"camera_control"`、当前 `generation_id`、`session_id`（1–128 UTF-8 字节）、非负安全整数 `sequence` 和 `operation:"acquire"|"pose"|"release"`。`pose` 另需世界米制 `position:[x,y,z]`（各分量有限且在 ±1000 内）、`yaw_deg`（有限，±360000）及 `pitch_deg`（有限，±89）。Yaw 为零朝向 +X，正值转向 +Y，正 pitch 朝上，不施加 roll。成功响应均包含 `accepted:true`、当前 generation、`position`、`yaw_deg` 和 `pitch_deg`。Acquire 返回已有位姿以避免跳变；release 保留最后位姿。Stop/运行拆除隔离 EOS 控制会话。过期 generation、错误设备、无效操作和超限位姿被拒绝。RoboCasa 仅为选中的自由相机声明控制能力，立即更新缓存的旁观帧，并在每次渲染（包括失败）后恢复共享渲染相机。位姿渲染失败时保留此前已确认的位姿和缓存帧。

<a id="node-interface-layer-target"></a>

## 节点接口层目标

目标为 IsOS **0.2.2** 与保存图格式 **0.2.1**。先构建经过验证的本地源码包，确认此版本管理器接受其清单、节点声明、负载和适配器 ABI。产品兼容性、清单模式、节点类型、图格式和套接字协议各自独立。调整版本要求前须用实际验证器证明兼容性。已发布包字节保持不变。

保持包节点层精简。每个选定服务和设备使用一个绑定，在现有 C++ 适配器边界转换类型化请求和回复。仿真、设备操作和 Stop 复用原生服务与 RoboCasa worker。EOS 继续拥有 Dispatcher 准入、截止时间、回执与 Run 隔离，IsOS 继续监督所选服务。私有套接字仅供 owner 使用，评测数据保留在独立边界。

| 角色 | 拟议的 MuJoCo 接口 | 返回及生命周期 |
| --- | --- | --- |
| 发布者 | 相机画面及底盘、机械臂、夹爪和躯干实测观测 | 发布保留源时钟和序列的类型化样本。样本独立于命令回执。Stop 隔离已结束 Run 的样本。 |
| 订阅者 | 经现有 EOS 相机 owner 处理自由相机控制事件 | 接收类型化事件，投递可确认准入。相机 owner 另行返回带关联标识的位姿。 |
| 服务 | 现有执行器命令及机械臂模式端点，明确声明请求和回执端口 | EOS 将输入绑定到所选 Dispatcher 部件并返回一份类型化关联回执。回执报告此边界的命令结果，物理效果通过观测确认。 |
| 动作 | 产品调用方确有需要时，再引入有界多步操作 | 需要 owner 托管目标 ID、可选反馈、结果、状态、取消与 Stop 证明。EOS 提供符合这些约束的具体准入路径后，方可开放包动作。 |

同一节点可组合多个角色。每项绑定保留精确类型、负载标识、端口、载体与投递模式。现有 EOS 硬件端点通路准入经 Dispatcher 的服务。动作声明或回执输出本身不提供动作运行时。

**实施顺序**

1. 清点 IsOS 0.2.2 的清单与 SDK 输入，在干净环境运行包 Check，记录首先被拒绝的字段、能力或 ABI。声明支持前解决全部不兼容项。
2. 围绕已验证的服务与设备绑定重写声明及适配器入口。兼容时保留现有图路径、已准入端口和精确包引用。对不兼容接口明确升级版本。让图准备工具遵循保存实例模式，并保留硬件 ID 到快照资源名的映射。
3. 用精确已验证归档检查原生及 RoboCasa 包图。覆盖全部贡献设备和端口、关联服务成功与拒绝、过期 Run 和修订、传输故障及确认 Stop。通过现有 owner 通路检查相机与实测关节观测，独立验证 Dispatcher 的命令准入。
4. 后续若需要动作，在对外声明前单独验证 owner 支持，涵盖重复目标 ID、反馈和结果关联、取消竞争及执行期间 Stop。
