# 开发与验证软件包

[English](../docs/development.md) · [Docs](README_cn.md)

使用 C++20、根目录 CMake 与格式配置。`src/mujoco/` 拥有原生场景引擎，`src/isos/` 拥有原生服务，`src/plugin/` 拥有 EOS 适配器；`robocasa_core/` 与 `tools/robocasa_worker.py` 拥有 Python 硬件边界和独立服务。`tools/nodes.py` 与 `tools/bundle.py` 声明并打包两个服务。

## 开发流程

从已确认集成目标创建聚焦的 `fix/`、`test/`、`docs/` 或 `refactor/` 分支，保留无关改动。公共行为变化时，同步更新所属节点、包或核心契约、实现、样本、示例及双语文档。独立审查、PR、测试分支、合并和清理遵循[共享发布规则](conventions.v2.0.0_cn.md#变更与发布流程)；本地检查不发布软件包。

新增设备或场景时先定义问题与支持能力，再更新 `tools/catalog.py` 或 `tools/nodes.py`、服务处理、适配器转换、包配置和所属参考页。保持 EOS Dispatcher 准入与 Stop 证明、精确版本身份、原生/RoboCasa 设备隔离及评测隐私。移除组件前检查构建、安装包、运行时和测试调用方。

## 常规检查

使用实际 MuJoCo 安装路径，将完整命令输出保存到忽略目录 `data/test/<run-id>/`。Ubuntu 22.04 构建配置及宿主要求见[开始使用](start_cn.md#ubuntu-2204-构建)。

```sh
cmake -S . -B build -DMUJOCO_ROOT=/absolute/path/to/mujoco-3.3.1
cmake --build build -j4
ctest --test-dir build --output-on-failure
python3 tests/catalogtest.py
python3 tests/nodes.py
python3 tests/release.py
python3 tests/config_modes.py
python3 tests/build_env.py
python3 tests/fixtures/strict_socket/check.py
python3 tests/fixtures/strict_stop_lane/check.py
python3 tools/check_docs.py --all
git diff --check
```

按根目录配置，对修改的 C++ 文件运行 `clang-format --dry-run --Werror`。Python 硬件变化需要桩单元测试：`PYTHONPATH=. .local/robocasa-venv/bin/python -m unittest discover -s tests -p 'robocasahardware.py' -v`；记录回放变化使用 `robocasarecord.py`，私有工作进程使用 `robocasaworker.py`。标准负载变化还需用所选 IsOS profile 程序和已构建插件运行 `tests/eos_contracts.py`。在变化的真实边界检查成功、拒绝、服务失败与 Stop。上方完整回放依赖已准备的模拟环境，只能证明其声明范围。

文档检查器验证双语树、根指南、源码 README 和样本 README 的相对文件及章节锚点。纯文档变化运行它、两个固定设计检查及相关声明检查；目录迁移不代表新运行时或发布验收。移动共享规范时保持其与对应上游版本逐字节一致。

## 文档重构验证 2026 年 11 月 20 日

运行上方文档检查、R05/R06 固定设计检查、`tests/catalogtest.py`、`tests/nodes.py`、`tests/release.py`、`tests/config_modes.py`、`tests/build_env.py` 和 `git diff --check` 均通过。链接检查覆盖 46 个 Markdown 文件，损坏相对链接为零；双语各 19 页，路径镜像一致，共享规范仅移动、字节未变。R05/R06 分别检查 31/48 个固定案例；目录、节点、发布、配置测试分别通过 8/17/1/2 项，构建环境隔离检查通过。`python3 -m py_compile tools/check_docs.py tests/fixtures/strict_socket/check.py tests/fixtures/strict_stop_lane/check.py` 也通过。完整命令和输出位于忽略目录 `data/test/20261120-docs-rewrite/`。本次只验证文档与声明边界，没有重新执行 CTest、真实 Gym 或托管包验收，也不发布软件包。

<a id="完整接口回放"></a>
## 完整接口回放

此回放分别检查原生仿真器与隔离的 RoboCasa 服务的硬件边界。测试复制 MJCF 并修改模型名称，同时保留有许可证的网格资源及声明的基准 profile。原生回放以严格模式和实时 X11 图形窗口启动软件包可执行文件，检查相机、底盘、机械臂和夹爪的健康及观测，拒绝越界运动，移动底盘、机械臂和夹爪，在伴随套接字上验证停止，拒绝过期运动，并确认子进程和套接字清理。测试自行退出。

```sh
python3 tests/full_interfaces.py build/eos-mujoco-sim assets/scene.xml \
  data/test/<run-id>/native --gui
```

RoboCasa 使用上游 Gym 环境，而非原生 C++ 引擎。测试固定厨房前，使用 `./tools/robocasasetup.sh --full` 安装固定版本的完整物体资源。三厨房测试分别在 `1:1`、`2:2`、`3:3` 记录三个有界动作，显示实时相机窗口，在最后一帧后自动关闭，再无窗口地重放相同动作并比较结果。文件保存在忽略目录 `data/test/`。

资源安装会在终端显示各压缩包的缓存、下载和解压状态。下载时约每五秒显示已接收字节数；服务器提供总长度时，还显示总量和百分比。下载中断后，若服务器支持字节范围请求，`.part` 文件可以续传。

```sh
python3 tests/full_robocasa.py .local/robocasa-venv/bin/python \
  tools/robocasahrun.py data/test/<run-id>/robocasa
```

在软件包边界，对固定到候选版本的原生和 RoboCasa 完整预设图及本地包 TOML 运行 IsOS `pkg check`。它重新构建并验证精确字节、应用每张图，检查已准入的观测和命令、拒绝、服务失败、停止及套接字清理。随后 `tests/package_logs.py <check-output>` 检查 IsOS 将各服务的就绪行捕获为 `package_service_output`，带有包标识、实例、输出流及运行 ID，并检查 EOS 日志使用同一运行 ID。JSONL 信封和持久日志池归 IsOS 所有；软件包只写入有界服务输出。相邻仓库可用时，参阅 IsOS [日志指南](https://github.com/Island-Team/isos-p/blob/master/docs/isos/core/logger.md)。

```sh
ISOS_AETHER_BIN_DIR=<isos-build-directory> isos pkg check \
  --source "$PWD" --version <candidate-version> --output <empty-output-directory> \
  --graph <native-graph.json> --graph <robocasa-graph.json> \
  --package-config <local-package.toml>
python3 tests/package_logs.py <check-output-directory>
```

## IsOS 托管渲染和 Stop 验证

按上文执行完整接口回放。使用 `python3 tests/package_logs.py <check-output>` 核查软件包标准输出时，设置 `ISOS_LOG_DETAIL=verbose`。RoboCasa 图选择 `services.robocasa.render_backend = "glx-software"`，并让 IsOS 能访问 X11 显示。回放对两个后端验证观测、命令接受与拒绝、确认 Stop 和清理服务套接字。

桌面验收使用现有 RoboCasa 图的副本，保留四路 1280 × 720 相机配置。选用候选软件包后，Check 和 Apply 成功，EI 与 EOS 均确认 Run，收到相机帧，且两方均确认 Stop。证据保存在忽略目录 `data/test/current-isos-interfaces/`。

<a id="node-interface-verification"></a>

## 节点接口层验证，2026 年 12 月 12 日

使用 IsOS 0.2.2 构建已提交的 MuJoCo 源码 `a4f53a2`，在隔离目录运行[完整接口回放](#完整接口回放)的双图 `isos pkg check`，并用 `isos pkg verify` 验证该精确归档。两个已保存图均通过 Apply、托管观测/命令和 Stop 验证。 输出位于本地忽略目录 `data/test/20261212-node-interface-layer/`，软件包保持为本地候选。

`cmake --build .local/package-build --target mujoco-eos-node eos-mujoco-sim -j2`、插件/严格套接字/Stop/RoboCasa 相关的 19 项 CTest、软件包归档相关的 3 项 CTest 及原生完整接口脚本通过。以所选 Aether 检出的 Python 运行 `tools/check_sdk.py`，通过 7 项节点声明、28 项 EOS 图准入用例和 15 个 EI 负载描述符的检查。使用同一检出运行 `tests/robot_graph.py --isos-root <aether-checkout>`，通过当前保存节点模式及快照资源映射检查。

<a id="hardware-declaration-verification"></a>
## 硬件声明验证

运行 `python3 tests/nodes.py` 和 `python3 tests/robot_graph.py --isos-root <isos-checkout>`，检查分组声明是否驱动预设与发现式组图接口。用所选 IsOS 检出目录、EOS 二进制和新构建的插件运行 `tools/check_sdk.py`。EOS 准入检查覆盖默认执行器输入、原生机械臂 `pose`、RoboCasa 机械臂 `mode`、RoboCasa 底盘 `twist`，以及拒绝第二个 Dispatcher 部件绑定同一机械臂。使用[完整接口回放](#完整接口回放)验证运行行为和 Stop。

2026 年 12 月 13 日，全部 37 项 CTest 与 SDK 检查通过，包含 36 项图准入用例。IsOS 0.2.2 使用原生图和新发现的 PandaOmron RoboCasa 图，对源码提交 `ef6921e` 构建的确切归档完成资格验证。两个运行均确认 Stop。`tests/package_logs.py` 在保留日志中将各服务的就绪记录与 EOS 和对应的已准入运行回执关联。归档 SHA-256 为 `1f72f313fe5531bcfa3641b37824885a73c4acf3b37edc0124553593373c49af`。回放证据位于已忽略的 `data/test/20261213-hardware-node-declarations/`。

<a id="interaction-route-todo"></a>
## 交互路线验收 TODO

当前软件包显式声明发布者、订阅者及服务角色，EOS SDK 检查已验证这些声明。以下项目继续跟踪跨归属方的路线验收。
- [ ] 扩展组合所有者回放，将捕获帧传给已准入订阅路线，并在捕获进行中 Stop。使用 `python3 tests/full_interfaces.py build/eos-mujoco-sim assets/scene.xml data/test/<run-id>/native --gui` 作为现有服务边界基线，再加入所有者路线断言；此基线本身不证明未来路线。
- [ ] 拒绝不可用服务、过期运行/修订、错误设备、无效帧、阻塞消费者和缺失路线；确认运动仍须 Dispatcher 准入，结果不确定的命令不会换新 ID 重放。
- [ ] 描述路线已支持前，同步双语文档并保存完整跨所有者证据。

## 机器人全身候选验证，2026 年 11 月 22 日

使用 `PYTHONPATH=. .local/robocasa-venv/bin/python -m unittest discover -s tests -p 'robotbody.py' -v` 验证多臂发现、缺失观测、躯干实测米制通道、未知绝对控制、缩放后非零的中性动作拒绝和 Stop 门控；原硬件与 worker 套件仍须通过。`tools/robot_graph.py` 从真实控制器 manifest 生成图片段。

准备好的固定运行时中，PandaOmron 成功读取七个设备（三相机、机械臂、夹爪、底盘、躯干），提交四种控制并验证重复 ID 不重复执行，独立 Stop 边界返回 `stopped`。Release 构建和 35 项 CTest 全部通过，包含原生插件、严格 socket 与 Stop。固定底座 `Panda` 无法加载当前厨房：上游 reset 要求 `mobilebase0_joint_mobile_yaw`，因此不声明为已验证配置。多臂桩测试不代表所有上游机器人及未安装模型/IK 依赖均已验证。完整日志及生成 manifest 位于忽略目录 `data/test/20261122-body/`。软件包仍为未发布本地候选，完整 EI 模型控制行为与硬件资格验证分开。

`python3 tests/plugin_body.py build/libmujoco-eos-node.so` 额外验证原生适配器边界：躯干米/弧度混合通道、重复名称与无效单位拒绝、manifest 摘要变化导致 readiness 拒绝。

最终源码 `c496ca0` 使用当前 `ISOS_AETHER_BIN_DIR`、`ISOS_EI_BIN_DIR` 和 `MUJOCO_ROOT`，执行 `isos pkg check --source "$PWD" --version 0.2.8 --output <empty-output> --graph <full-native-graph> --graph <full-discovered-RoboCasa-graph> --package-config <private-package.toml>` 通过。两套完整服务图验证精确 Apply、readiness、类型化观测/动作、陈旧身份与身份冲突拒绝、子进程失败、确认 Stop 和 socket 清理。修正 manager replay 的服务作用域日志路径后，`python3 tests/package_logs.py <check-output>` 也验证两套必需 manager/EOS 日志身份通过。证据保留在忽略目录 `data/test/20261122-body/qualification-final/`；`check.json` 记录 `qualified:true`、归档 SHA-256 `375ef3865871a91677a074b767bfc635189966ed839168411f919ee6c8825d43`、资格 SHA-256 `b192a87f467985ae1250c570b139b9e28efe3cda5483d074207634ecb74a3655`。这证明本地候选，不代表发布或自主任务成功。

2026-11-23 相机节点验证：`python3 tests/nodes.py`、`PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py`、`python3 tests/robocasaworker.py`，以及 `.local/robocasa-venv/bin/python tests/camera_views.py --assets ABSOLUTE_ASSETS`。CMake 构建及全部 35 个 CTest 测试通过。实际 PandaOmron 三个 agent 相机和一个独立自由相机均渲染 1280 × 720 RGB。证据保存在忽略目录 `data/test/20261123-camera-node/`；未发布候选。

相机候选另通过 `python3 tests/eos_contracts.py --eos-profile <current-aether-profile> --plugin .local/package-build/libmujoco-eos-node.so --output <evidence>/eos-contracts`（七种类型、21 个图准入用例、九种负载 schema）。执行 `ISOS_AETHER_BIN_DIR=<current-bins> ISOS_EI_BIN_DIR=<ei-bin> MUJOCO_ROOT=<local-mujoco> isos pkg check --source "$PWD" --version 0.2.8 --output <empty-short-output> --graph <native.nodes.json> --graph <robocasa.nodes.json> --package-config <private-package.toml>` 后运行 `python3 tests/package_logs.py <check-output>`。Unix 套接字应使用短的真实隔离 home/output 路径，并使用支持声明采样频率与图像输出上限的当前 EOS 构建。采样频率声明使用受支持的 `positive_integer`，范围 1–60 Hz。两套真实服务图均通过；准确摘要见[包验证记录](package_cn.md#相机候选验证2026-11-23)。

虚拟相机控制验证，2026 年 11 月 23 日：`cmake --build build -j2`、`ctest --test-dir build --output-on-failure`（35/35）、`python3 tests/native_camera.py build/eos-mujoco-sim "$PWD/assets/scene.xml"`、`python3 tests/robocasaworker.py`（15 项）、`PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py`（10 项）和 `.local/robocasa-venv/bin/python tests/camera_views.py --assets "$PWD/.local/robocasa/robocasa/models/assets"` 均通过。旁观 yaw/位置更新改变原生真实 JPEG 及 RoboCasa 真实 RGB 渲染，RoboCasa agent 像素保持不变。验证涵盖能力探测、过期 generation、无效请求、释放和 worker Stop 拒绝。证据位于忽略目录 `data/test/20261123-monitor-camera/`。源候选仍为 0.2.8，未发布；浏览器会话隔离由 EOS/UI 验证。

旁观相机行原点回归，2026 年 11 月 24 日：`PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py` 通过 11 项测试，含非对称缓存 RGB 行；`python3 tests/robocasaworker.py` 通过 15 项测试。`.local/robocasa-venv/bin/python tests/camera_orientation.py` 渲染真实 MuJoCo 红蓝标记：高处红标在低处蓝标上方，+10° pitch 使红标屏幕 Y 从 59.77 移至 112.29 px（向下），证明视线向上。`.local/robocasa-venv/bin/python tests/camera_views.py --assets "$PWD/.local/robocasa/robocasa/models/assets"` 通过真实 PandaOmron acquire 后同位姿连续性及 agent 相机不变验证。证据：`data/test/20261123-monitor-camera/{orientation.txt,robocasa-render-orientation.txt,body-orientation.txt,worker-orientation.txt}`。修复仅针对直接控制缓存误用自下而上原始行，不改变相机坐标或 UI 符号。

自由相机恢复验证，2026 年 11 月 30 日：隔离候选将此前已实现的 `e0d3d3a`、`6aee92d` 和 `cd8c77f` 恢复到当前源码。`python3 tests/nodes.py`（20 项）、`python3 tests/robocasaworker.py`（16 项）、`PYTHONPATH=. <robocasa-python> tests/robotbody.py`（12 项）、`<robocasa-python> tests/camera_orientation.py`、`python3 tools/check_docs.py --all` 及 `python3 tests/eos_contracts.py --eos-profile <current-aether-profile> --plugin <build>/libmujoco-eos-node.so` 全部通过（七种类型、21 项图准入、10 个 schema）。保留本地命令结果修改的 Release 构建通过 `ctest --test-dir <build> --output-on-failure -R 'native-camera-size|engine-test|robocasa-worker-contract|strict-socket$|strict-stop-lane$'`（五项）。覆盖相机选择拒绝、过期 generation、畸形请求、Stop/故障拒绝、渲染回滚及原生命令结果。完整证据保存在忽略目录 `data/test/free-camera-control/`。这是本地候选，不是包发布或完整部署 Run。

## SDK 封装验证

### 硬件接口对齐核对，2026 年 12 月 5 日

以明确选定的 IsOS `56b84dcc5df9944f1cee3a894b7e0dc5ab4b3e02` 核对 MuJoCo 源码 `2385390f07c7654fe86b03ba2aa8aa0dba239ede`。硬件 ABI 头文件逐字节一致。七类贡献节点声明通过所选节点 schema；所用十三个数据类型描述符（含仅声明的回执）均能从所选源码的规范目录解析，并通过 `DataTypeRegistry` 组合。相机、底盘、机械臂和夹爪中英文参考页的十六个 JSON 示例均通过 JSON Schema 验证、拒绝额外顶层字段，且双语示例一致。这些检查没有要求修改运行接口。示例通过不代表运行中的插件必定生成或接收相同载荷。

使用所选检出的现有 `ei/.venv/bin/python`，`tests/check_sdk.py --isos-root <selected-isos>`（3 项）、`tests/robot_graph.py --isos-root <selected-isos>`（4 项）、`tests/nodes.py`（20 项）和 `tests/robocasaworker.py`（16 项）均通过。`PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py` 通过 12 项桩测试。`python3 tools/check_docs.py --all`、`python3 tests/fixtures/strict_socket/check.py` 和 `python3 tests/fixtures/strict_stop_lane/check.py` 均通过；冻结矩阵仅为静态证据。worker 测试需要本地 Unix socket；沙箱拒绝该操作，脱离该限制重跑同一套测试后通过。日志与补充核对脚本保存在忽略目录 `data/test/20261205-hardware-alignment/`；在本机已准备的检出中运行 `<selected-isos>/ei/.venv/bin/python data/test/20261205-hardware-alignment/audit.py --isos-root <selected-isos>` 可复现补充核对。JSON Schema 验证不解码示例中截短的 JPEG。

本地检出没有已构建插件，且缺少 C++ Protobuf/gRPC 开发依赖。没有下载依赖或仿真资源。针对这两个精确源码提交，C++ 构建、适配器 CTest、新构建 EOS 的准入检查、真实服务故障/Stop 回放及所选服务的 IsOS 包资格验证仍未验证。声明运行兼容或发行资格前，须按现有流程完成这些检查。

针对所选 IsOS 源码及新构建的核心二进制运行 [SDK 兼容性检查](package_cn.md#从封装层使用五部分-sdk)。在本仓库根目录运行其他封装检查：

```sh
python3 tests/check_sdk.py --isos-root /absolute/path/to/isos-p
python3 tests/robot_graph.py --isos-root /absolute/path/to/isos-p
python3 tests/nodes.py
python3 tests/robocasaworker.py
PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py
ctest --test-dir build -R 'eos-node-plugin' --output-on-failure
python3 tools/check_docs.py --all
```

2026 年 11 月 30 日本地验证通过：三项模式/ABI 检查（含拒绝）、四项保存图准备检查、二十项声明测试、十六项 worker 测试、十二项桩实现身体测试及四项原生适配器 CTest。兼容性工具通过七个声明、21 项 EOS 准入案例及十二个 EI 兼容载荷描述符。日志位于忽略目录 `data/test/five-part-sdk/`。这些检查不能替代完整托管 RoboCasa 包资格验证。

## 原生节点文档验证，2026 年 12 月 5 日

原生相机、底盘、机械臂、夹爪参考页按用途、输入输出、payload 字段、设置及示例整理，精简内部实现说明，保留必要的使用限制和参考链接。修改说明现有源码 0.2.8 候选，保留 RoboCasa 参考，不改变运行时行为，也不发布软件包。相机输入以共享 IsOS schema 为准，不使用私有 socket 信封；原生夹爪 `opening` 保留现有的数值随闭合增大的驱动关节百分比。

验证命令为 `python3 tools/check_docs.py --all`、`python3 tests/fixtures/strict_socket/check.py`、`python3 tests/fixtures/strict_stop_lane/check.py`、`python3 tests/catalogtest.py`、`python3 tests/nodes.py`、`python3 tests/release.py`、`python3 tests/config_modes.py`、`python3 tests/build_env.py` 和 `git diff --check`，均通过。完整命令与输出保存在忽略目录 `data/test/20261205-native-node-docs/`。其中保存的 `check_examples.py` 另行解析四组中英文页面的全部 16 个 JSON 示例，对比双语示例，核对原生 profile 绑定与预算，并按本机 IsOS `contract/schemas/node/` 定义检查相关类型、必填项、枚举、范围及额外字段规则。在本机已准备的检出中运行 `python3 data/test/20261205-native-node-docs/check_examples.py` 可复现该补充检查。此环境缺少 Python `jsonschema`，因此该脚本仅执行针对性的关键字检查，不是完整 JSON Schema 实现，也不解码截短的示意 JPEG。未重跑 C++ 构建、CTest、真实 EOS 准入或 IsOS 软件包资格验证。
