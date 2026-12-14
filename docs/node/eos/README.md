# EOS hardware nodes

[Node index](../README.md), [中文](../../../docs_cn/node/eos/README_cn.md)

MuJoCo contributes EOS hardware types through a verified package. A saved node selects a registered type and binds one simulated device through its package adapter. IsOS launches the selected service. EOS admits each actuator command through the Dispatcher in the same EOS instance.

| Group | Native type | RoboCasa type |
| --- | --- | --- |
| [Camera](hardware/camera.md) | `eos.hardware.camera.device@v0.2` | Same type |
| [Base](hardware/base.md) | `eos.hardware.base.device@v0.2` | `eos.hardware.base.normalized_axes@v0.2` |
| [Manipulator](hardware/manipulator.md) | `eos.hardware.manipulator.device@v0.2` | `eos.hardware.manipulator.normalized_cartesian@v0.2` |
| [Gripper](hardware/gripper.md) | `eos.hardware.gripper.binary@v0.2` | Same type |
| [Torso](hardware/torso.md) | Unavailable | `eos.hardware.torso.normalized_axes@v0.2` |

**Actuator binding.** Select one command input per actuator and bind it to its corresponding Dispatcher part. Hardware presets supply the devices. Graph composition adds the Dispatcher and selects an input. Alternate inputs such as `pose`, `mode`, and `twist` have their own admission requirements in the group references.

**Feedback and Stop.** Actuator `receipt` declares the type of the correlated service reply. It uses declaration-only delivery. Read measured state through `observation`. Stop requires its own owner and adapter proof. The camera publishes images through `frame` and accepts spectator updates through the camera owner.

Each group reference covers ports, payloads, and operating limits for the source `0.2.8` candidate.
