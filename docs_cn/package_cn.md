# 软件包声明与验收

[English](../docs/package.md)，[Docs](README_cn.md)

本包贡献 EOS 硬件节点和两个由 IsOS 监督的服务。本页拥有包专属清单、资源及配置规则。[节点组](node/README_cn.md)拥有图端口；[适配器控制](core/adapter_cn.md)拥有私有套接字。通用发布清单准入仍由 IsOS 拥有。历史进程声明保留在[变更记录](changelog_cn.md)。

[Builder、Applier 和 Launcher](architecture_cn.md) 分别负责打包、应用图配置和监督运行。[部署指南](start_cn.md#isos-部署)提供构建、安装、Apply 和 Run 步骤。候选包版本为 `0.2.8`，发行清单模式为 `0.2.4`，保存图格式为 `0.2.2`，目标产品为 IsOS `0.2.2`。

当前候选版本将各执行器声明为服务和观测发布者。EOS Dispatcher 为通过准入的 `command` 或机械臂 `mode` 调用返回关联的 `command_receipt@v0.2`。仅用于声明的 `receipt` 端口描述回复类型，无图传输。写入成功表示控制请求得到确认；实际状态可通过观测端口测量。相机发布图像帧，并通过 EOS 相机所有者接收旁观事件。

## MuJoCo 包描述符与节点声明

本页定义当前硬件包声明，历史进程节点声明见[变更记录](changelog_cn.md)。RoboCasa 和原生机器人预设的运行控制字段见[控制契约](core/adapter_cn.md)。

可选的 `ubuntu22` CMake 构建配置使用独立的 `.local/package-build-ubuntu22` 目录，要求 Ubuntu 22.04/glibc 2.35 主机及 Python 3.11 或更新版本。开发和打包构建均使用此目录，并拒绝交叉编译。在现有包构建入口设置 `MUJOCO_BUILD_PROFILE=ubuntu22` 即可选择。仅此配置检查已安装模拟器和适配器的 ELF glibc 版本是否超过 2.35。不设置该变量时保留原有原生构建和打包检查。此配置不代表获得发布资格。

### 完整机器人硬件软件包

采集节点发布 `frame`。独立节点 `eos.hardware.camera.control@v0.2` 接收可选 Unix 套接字输入 `control: camera_control@v0.1`。EOS 相机归属方通过已验证的软件包服务处理该输入。参见[相机合约](node/eos/hardware/camera_cn.md)。

默认源码构建为尚未发布的 `0.2.8` 候选。执行器输入使用当前标准载荷模式和 `{owner:"isos",id:<data_type>,version:"1.0"}` 端口契约。EOS 经选定部件 Dispatcher 原样转发已验证载荷，软件包插件将其转换为原生或 RoboCasa 私有线路字段。非相机观测使用 `observation`，相机输出仍为 `frame`，躯干不伪造输出。截至 `0.2.7` 的版本保留旧声明与适配器转换。标准原生机械臂省略未执行的速度保证。每个软件包预设仍仅包含硬件；组合部件 Dispatcher，并为每个执行器选择一个命令输入。

0.2.8 的发布依赖 IsOS 软件包安装辅助程序描述符支持先完成审查和发布；随后才可对精确软件包做资格检查并发布。

`0.2.8` 源码候选版声明八种 EOS 硬件类型，并提供“原生机器人”和“RoboCasa 机器人”两套设备预设。每个实例以精确软件包版本同时锁定类型所有者和适配器所有者。这些类型位于 EOS 硬件层的 camera、base、manipulator、gripper 和 torso 分组；其他软件包可选择不同的层和分组。预设没有进程节点。IsOS 只启动已选节点引用的软件包服务，并管理子进程及日志，再把私有服务端点交给 EOS。EOS 通过 `isos_node_v2` 加载已验证的 `libmujoco-eos-node.so`，所有执行器命令均由 Dispatcher 准入。

准确节点类型见[EOS 硬件节点接口](node/README_cn.md)。以下字段遵循当前通用 IsOS 软件包发布及运行服务声明；IsOS 校验归档字节，并在 Apply 和 Run 解析主机配置。

| 声明 | 类型 / 单位 | 用途与必需值 | 缺失、验证及兼容 |
| --- | --- | --- | --- |
| `node_contributions.node_types[]` | 对象数组 / — | 相机、底盘、机械臂、夹爪、躯干的七个 EOS 类型 | 本预设必需；准确类型 ID 和端口见节点接口。未知类型拒绝准入。 |
| `node_contributions.runtime_services[].id` | 字符串 / — | `native` 或 `robocasa` 服务标识 | 必需且唯一，无默认值。 |
| `runtime_services[].entrypoint` | 包内路径 / — | `bin/eos-mujoco-sim` 或 `bin/robocasa-worker` | 必需、已验证、位于归档内；不得越界，无默认值。 |
| `runtime_services[].args` | 字符串数组 / — | 使用 `${socket}` 和已验证场景资源的启动模板 | 必需，引用须能从服务输入解析。 |
| `runtime_services[].config_service_type` | 字符串 / — | 选择 `native` 或 `robocasa` 配置 | 必需，须匹配已配置服务实例。 |
| `runtime_services[].node_types` | 字符串数组 / — | 服务可提供的类型 | 必需且非空，须由精确发布包贡献。 |
| `runtime_services[].resources` | 对象数组 / — | 原生场景选择器，绑定 `package-resources.json` | 原生服务必需；RoboCasa 缺省。 |
| `runtime_services[].environment` | 对象数组 / — | 子进程所需的已验证主机与服务值 | 缺少必需配置值时阻止 Run。 |
| `runtime_services[].requirements` | 路径与种类数组 / — | 所选服务的本地前提 | 原生服务要求 MuJoCo 库文件；RoboCasa 要求配置的 Python 解释器文件及资源目录。IsOS 只检查所选服务。 |
| `runtime_services[].required_node_settings` | 类型到字段映射 / — | 原生和 RoboCasa 已选相机节点必须提供宽高 | IsOS 在 Apply 时检查字段存在且整数值处于声明范围。 |
| `node_sets[].nodes[].profile.adapter.settings` | 对象 / — | `service_instance` 和 `device_id` 绑定预设设备 | 两个必需字符串，无默认值；IsOS 校验服务、类型和设备关系。 |

每个已选服务在私有监听器可用后向标准输出写入有界的就绪行，并在正常清理时写入停止行。IsOS 将标准输出和标准错误捕获为部署 JSONL 中的 `package_service_output` 记录，附带精确包 ID 和版本、服务实例、输出流、代际与运行 ID。EOS 使用相同运行 ID 写入自己的所有者记录。[完整接口回放](development_cn.md)检查此关联；日志读取和保留规则仍归 IsOS 所有。

每个相机硬件节点都有整数 `settings.camera_width` 和 `settings.camera_height`，允许范围为 64–2048 像素。两套预设均提供 1280 × 720。两个服务都要求已选相机节点提供这两个字段。IsOS 通过 `${selected_nodes.settings_json}` 传递已选设置：原生 `cam-0` 使用 `ISOS_NATIVE_CAMERA_SIZES`，RoboCasa 使用 `ISOS_ROBOCASA_CAMERA_SIZES`。原生模拟器按已选尺寸渲染并编码 JPEG；没有这些设置的直接模拟器运行仍使用场景尺寸。工作进程在创建 Gym 前校验已选相机 ID 和尺寸。当前 Gym 包装器让全部相机使用同一渲染尺寸，因此工作进程按已选最大宽高渲染，再将每路 RGB8 观测缩放到该节点的尺寸。图修改在 Apply 后的下次 Run 生效。软件包配置保留共享的本机路径、场景、任务和种子。先前精确版本的软件包仍按其原有相机配置行为运行。

`0.2.8` 候选版在原生适配器中把 RoboCasa RGB8 观测编码为 JPEG，再发出 `image_frame@v0.2`。其 RoboCasa 相机实例声明 `jpeg` 能力；工作进程套接字仍传输有界 RGB8。将锁定 `0.2.8` 的图用于发行版部署前，仍须完成软件包鉴定与发布。

对于 0.2.8，软件包描述符还声明了已验证的 RoboCasa 安装辅助程序。在交互式 IsOS CLI 中，若任一 RoboCasa 本机路径缺失，`isos pkg configure island/mujoco-sim@0.2.8 --service robocasa` 会先询问，再下载固定版本的 RoboCasa 源码、Python 3.11 环境和首个任务的资源，并将所得路径写入配置草稿供操作员检查。拒绝下载后仍可手动配置路径。Web 表单仍需手动填写路径。安装数据保存在 IsOS 部署专用目录，不进入已验证的软件包。

`config/package-config.json` 为通用 IsOS 软件包配置界面声明中英文标签和说明。`services.native.scene` 枚举提供已验证的 `pick-place` 和 `navigation` 场景 ID，默认选择 `pick-place`。`services.robocasa.task` 枚举目前仅提供已通过本地冒烟回放验证的 `CloseFridge`，并默认选择该任务；固定版本的上游任务注册表中还有其他任务，但尚未逐项完成本包选择器的验证。IsOS 根据描述符选项校验所选值。`config/package.toml` 提供 `[package]`、`[host]`、`[services.native]` 和 `[services.robocasa]`。已选原生服务需要本地 MuJoCo 3.3.1 目录；已选 RoboCasa 服务需要本地资源及明确选定的 Python 解释器。这些大型主机资源不随软件包下载。路径属于本地部署配置，不属于图节点设置。每个硬件适配器通过 `service_instance` 选择服务；IsOS 在 Apply 与 Run 时解析它。

**Apply 检查器。** 归档包含静态链接的 `bin/mujoco-package-check`，构建时将其 SHA-256 写入包配置描述。Apply 通过 IsOS 单次检查器协议提交包配置快照与所选服务标识。所选服务的宿主路径必须为绝对路径，RoboCasa 解释器与资产路径必须不同。若错误字段存在，结果包含配置指针。检查器在沙箱中验证提交值，实际宿主文件与服务启动由 IsOS 单独检查。执行 `ctest --test-dir .local/package-build -R '^package-check$' --output-on-failure` 可在不启动服务的情况下验证成功与拒绝。

使用 `./build.sh --output 绝对路径的空目录 --version 0.2.8` 或更高的未使用版本构建候选版。截至 v0.2.6 的已发布标签保持不变。只有两套预设都通过 IsOS `pkg check` 回放，包括拒绝、崩溃、日志和停止场景，候选版才可发布。

在 IsOS 中打开**软件包配置 → RoboCasa 服务 → 渲染后端**，选择由软件包管理的工作进程使用的渲染器。新配置默认为**软件 GLX（X11）**（`glx-software`），要求管理器环境中的 `DISPLAY` 指向可访问的 X11 显示。主机具备兼容的 GPU 驱动时，可选择 **EGL（无显示）**（`egl`）启用硬件渲染，包括桌面环境。EGL 工作进程会清除继承的软件 GLX 设置。已保存的选项优先于默认值。更改渲染后端后，保存包配置并重新 Apply。

RoboCasa 启动器通过 `ISOS_PACKAGE_PYTHON` 接收 `host.python_interpreter`，用 `-B` 执行包内 worker。软件包包含 Python 源码，不包含冻结的 Python 二进制文件或 RoboCasa 环境。IsOS 在 Apply 和 Run 校验所选解释器和资源路径；启动器还要求解释器可执行。缺少 Python 模块或环境不兼容时，worker 在健康检查就绪前启动失败。只选原生服务时不要求 Python。

构建器从 [EOS 硬件分组声明](../tools/node/eos/hardware/) 导出节点描述。IsOS 将验证后的描述导入节点库。RoboCasa 组图工具使用同一声明选择观测端口和默认命令输入。设备发现提供可用实例与控制器元数据；Apply 仍由 EOS 验证实际节点、端口与 Dispatcher 绑定。

## 已验证场景与设备资源

`package-resources.json` 使用 `contract:"isos.package-resources@v1"`、字符串 `schema_version:"0.1.0"` 和必需的 `resources` 数组。资源 ID 是稳定选择器，不是可执行路径或图身份。构建器从已检查的原生场景/设备描述符生成目录；IsOS 在 Run 前验证归档文件与所选资源。

| 资源字段 | 类型 / 单位 | 含义、默认与验证 |
| --- | --- | --- |
| `kind` | 字符串 / — | 必需，`scene` 或 `device`，无默认。 |
| `id` | 字符串 / — | 必需且唯一的稳定资源 ID，无默认。 |
| `label`, `description` | 字符串 / — | 必需且非空的展示文本，无默认且不授予执行权限。 |
| 场景 `path` | 字符串 / 包内相对路径 | 必需、受包含约束的普通 MJCF 文件；拒绝路径穿越或符号链接逃逸。 |
| 场景 `sha256` | 字符串 / — | 必需、精确场景字节的小写 SHA-256；不匹配时拒绝选择。 |
| 设备 `metadata.device_kind` | 字符串 / — | 必需，`camera`、`base`、`manipulator` 或 `gripper`，无默认。 |
| 设备 `metadata.scene_ids` | 字符串数组 / — | 必需、非空且唯一的已声明场景引用；所选场景须支持设备。 |

原生描述符 `backend-v2.json` 另行固定 `catalog_version:"0.1.0"`、支持的场景 profile 和私有设备映射。`tools/catalog.py` 拒绝不完整元数据、未知 profile、重复 ID、缺失模型元素或摘要不符。资源目录不描述 RoboCasa Gym 环境。旧精确包字节保留其描述符结构；schema 和包发布版本相互独立。

## 当前包装器准入（schema 0.2.4）

尚未发布的 0.2.8 候选包使用清单 schema `0.2.4`。软件包保持仅硬件范围：七种 EOS 硬件类型、两组设备预设和两个由 IsOS 监督的服务。本体准备工具生成 `0.2.2` 格式的图。端口载荷与 `isos_node_v2` 保持现有版本。软件包没有需要文本编辑器或 Unicode 长度约束的节点字符串设置，因此不声明节点扩展，也不要求 `node-extensions-v1`。场景、任务和种子仍是共享服务配置。

清单在 `contracts` 中声明软件包的固定 UUID。每个归档包含 `package-lineage.json`，其中的 UUID、软件包 ID 和精确版本与清单一致。源码构建在各版本间沿用同一 UUID。Center 登记与发布资格验证各自独立。

当前相机宽高设置是 64–2048 px 的必填整数；预设显式提供 1280 × 720。由于服务交接要求已保存节点设置中存在实际值，类型不声明默认值。RoboCasa 任务和种子是软件包配置的必填字段。种子为无符号 32 位整数（0–4294967295），表单和 TOML 模板均使用 42；worker 在创建 Gym 前也拒绝越界种子。表单默认值不替代缺失的 TOML 值。

`./build.sh --output ABSOLUTE_EMPTY_DIRECTORY` 选择当前源码候选版本；`--version 0.2.x` 可选择规范格式的后续未发布候选版本。两个构建入口均拒绝低于当前候选版本的历史版本，因为当前配置与接口不能重建这些历史发行包。本地发行标签不阻止显式选择的源码构建，包括干净 HEAD 变化后重新构建已登记的源码版本。这些构建仍是本地源码候选；IsOS 资格验证和发布检查负责未占用目录版本、已发布标签及发行工件的不可变性。

运行 `python3 tests/nodes.py`、`python3 tests/build_env.py`、`python3 tests/config_modes.py`、`python3 tests/robocasaworker.py` 和 `python3 tests/bundle.py BUILD/eos-mujoco-sim MUJOCO_ROOT`，检查声明、调用方式、配置隔离、worker 失败与 Stop，以及当前归档迁移。归档检查验证配置和资源摘要、设置助手与可执行服务入口，随后检查原生采集、拒绝、Stop 和缺失 RoboCasa 解释器。完整资格验证仍需在干净源码上运行 `isos pkg check`，提供两个服务的图和部署本地软件包配置。

0.2.8 候选通过原始复合控制器发现支持的 RoboCasa 全身部件。[全身准备工具](core/robocasa_cn.md)生成精确硬件、Dispatcher 和模型动作声明，并固定运行时 manifest 摘要。固定 preset 保持为兼容示例。服务配置新增必填 robot 模型；躯干 observation 使用真实 joint_channels@v0.1，保留移动/转动关节单位。

## 本地候选资格验证，2026 年 11 月 22 日

从源码 `d0d6cda4b4cdc50849498f8f54f73231e3c36428` 构建的未发布0.2.8候选，针对完整原生服务图与自动发现的 PandaOmron 服务图，通过当前 IsOS 软件包资格验证。归档 SHA-256 为 `b125e54a8db1867ebd67148199f777bbf65675d21b9081c2838610ce5097f3d2`；资格 SHA-256 为 `2ff22a77f0adbac94af9ad54cfdc0244988ee9ca7e5fdbefa6b6c4eb85ab9808`。检查覆盖精确 Apply/readiness、全部类型化观测/动作、身份拒绝与去重、子进程失败、确认 Stop、socket 清理及必需服务/EOS 日志身份。完整本地证据保留在忽略目录 `data/test/20261122-body/qualification-clock-stable/`，`tests/package_logs.py` 通过。

候选包含显式观测采集时钟、暂停世界保留真实仿真采样时间，以及24步有界初始 Stop 稳定窗口，连续两次测量证明的容差不变。独立空闲 worker 测试在没有先发运动命令时确认 Stop。固定底座 `Panda` 对当前固定厨房仍未验证，因为 reset 要求移动底盘 yaw 关节。可选不支持控制器保持不可用；本地资格验证不代表发布标签/版本或自主任务成功。复现命令见[开发验证](development_cn.md)。

当前 0.2.8 相机节点提供 1280 × 720 默认值及可调 JPEG 质量/采样频率，新增独立自由旁观相机；详细接口见 [相机节点](node/eos/hardware/camera_cn.md)。

## 相机候选验证，2026-11-23

源码 `258b4163046c65d78f692bf654b2a34b69bf4f66` 通过当前 IsOS 隔离 `pkg check`，覆盖完整原生与四相机 RoboCasa 图。静态验证、原生 ABI、owner 准入、托管观测/命令/拒绝、服务故障、关联日志与确认 Stop 均通过。归档 SHA-256 为 `b0a8a4ef8ef984dd6257eae79b8ea2dafcc9196706488680bc98a2663b55057e`；验证 SHA-256 为 `5e89da04c4bb8edd3cf1364c83f2583e3f5af3abdc7d093f99e28ed35706b615`。`tests/package_logs.py` 对两套图均通过。完整证据保存在忽略目录 `data/test/20261123-camera-node/qualification/`。这是本地 0.2.8 候选验证，不代表发布或模型完成任务。

## 从封装层使用五部分 SDK

[IsOS SDK](https://github.com/Island-Team/isos-p/blob/master/docs/api/sdk.md)分为 Node、IsOS foundation、IsOS、EOS 和 EI 五部分。本包在封装边界使用这些接口：`tools/nodes.py` 声明 Node 契约；IsOS 验证并监督两个包服务；EOS 托管原生硬件适配器并拥有 Dispatcher 与池准入；EI 消费已准入观测，并通过 EOS 提交动作。Foundation 机制保留在所属 SDK/传输接口后。本封装保留源时钟域，不增加独立时钟实现或直接 EI 依赖。物理、渲染、基准评分及 `robocasa_core` 独立于这些集成。

硬件适配器使用 `isos_node_v2`，而非通用软件节点宿主。部署前针对所选公开头文件构建，并验证贡献类型和载荷描述符。在本包检出目录中显式选择实际 IsOS 源码目录：

```sh
ISOS_SDK=/absolute/path/to/isos-p
"$ISOS_SDK/ei/.venv/bin/python" tools/check_sdk.py \
  --isos-root "$ISOS_SDK" \
  --eos-profile "$ISOS_SDK/target/debug/aether-profile" \
  --plugin build/libmujoco-eos-node.so \
  --output data/test/five-part-sdk/compatibility
```

检查前从所选源码构建核心二进制。工具根据公开模式验证七个节点声明、拒绝本地硬件 ABI 头文件变化、执行 EOS 目录/准入检查，并通过公开 EI 数据类型注册器组合所用十三个载荷描述符（含仅声明的命令回执）。摘要与核心日志保存在指定输出目录。这是本地兼容性证据；EOS 准入夹具使用核心投影，不证明管理器 Apply、EI 路由可用性、完整 RoboCasa 运行行为或发行资格。上述边界仍需遵循前文资格验证流程。

身体准备工具也可输出完整保存图，而非发现片段。发现前提见 [RoboCasa 准备](core/robocasa_cn.md)。显式填写受支持的 IsOS 版本范围：

```sh
.local/robocasa-venv/bin/python tools/robot_graph.py \
  --assets /absolute/path/to/robocasa-assets \
  --robot PandaOmron --task CloseFridge --seed 42 \
  --instance primary --robot-id robot --saved-graph \
  --isos-min 0.2.2 --isos-max 0.2.3 \
  --output /absolute/path/to/robot.nodes.json
```

该操作创建并关闭私有发现回合。保存图包含一条机器人记录、一个具名 EOS 实例、精确包依赖及发现的硬件与支持事件 ID 的 Dispatcher 节点。节点引用机器人范围内的 `hardware_id`，机器人注册表保存 Apply 使用的软件包、服务与设备选择器；观测成员和控制前置条件使用相同标识。保存图不包含仅用于发现的模型控制与清单元数据；省略 `--saved-graph` 可保留供模型配置使用的片段。审查图、安装固定版本包并配置服务后，通过 IsOS 验证、Apply、Run 并确认 Stop。生成图不会安装包或准入运动。
