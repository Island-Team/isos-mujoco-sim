# EOS 硬件节点

[节点索引](../README_cn.md) · [English](../../../docs/node/eos/README.md)

MuJoCo 通过已验证的软件包提供 EOS 硬件类型。已保存节点选择注册类型，并通过软件包适配器绑定一个仿真设备。IsOS 启动所选服务，EOS 通过同一实例内的 Dispatcher 对每条执行器命令进行准入。

| 分组 | 原生类型 | RoboCasa 类型 |
| --- | --- | --- |
| [相机](hardware/camera_cn.md) | `eos.hardware.camera.device@v0.2` | 同一类型 |
| [底盘](hardware/base_cn.md) | `eos.hardware.base.device@v0.2` | `eos.hardware.base.normalized_axes@v0.2` |
| [机械臂](hardware/manipulator_cn.md) | `eos.hardware.manipulator.device@v0.2` | `eos.hardware.manipulator.normalized_cartesian@v0.2` |
| [夹爪](hardware/gripper_cn.md) | `eos.hardware.gripper.binary@v0.2` | 同一类型 |
| [躯干](hardware/torso_cn.md) | 不可用 | `eos.hardware.torso.normalized_axes@v0.2` |

**执行器绑定。** 每个执行器选择一个命令输入，并绑定到对应的 Dispatcher 部件端口。硬件预设提供设备；组图时添加 Dispatcher 并选择输入。备用输入 `pose`、`mode` 和 `twist` 的准入要求见各分组参考。

**反馈与 Stop。** 执行器的 `receipt` 声明关联服务回复的类型，交付模式为仅声明。通过 `observation` 读取实测状态。Stop 需要独立的归属方和适配器证据。相机通过 `frame` 发布图像，通过相机归属方接收旁观视角更新。

首次阅读原生 MuJoCo 接口，可依次查看[相机](hardware/camera_cn.md#native-interface-walkthrough)、[底盘](hardware/base_cn.md#native-interface-walkthrough)、[机械臂](hardware/manipulator_cn.md#native-interface-walkthrough)、[夹爪](hardware/gripper_cn.md#native-interface-walkthrough)中的原生接口说明，了解端口、设置、payload 示例和审查参考位置。这些说明针对源码 0.2.8 候选，不代表新版本发布。
