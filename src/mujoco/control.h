#pragma once

#include <google/protobuf/struct.pb.h>

#include <mutex>
#include <string_view>

#include "engine.h"

namespace eos_mujoco {

inline constexpr auto kEndEffectorPoseCommand = "end_effector_pose_command@v0.1";
inline constexpr double kEndEffectorTranslationLimitM = 2.0;
std::string HardwareCommandErrorMessage(std::string_view code);
Command ParseEndEffectorPose(const google::protobuf::Struct& payload);

class DevControl {
 public:
  explicit DevControl(SimEngine& engine) : engine_(engine) {}
  google::protobuf::Struct Observe(std::string_view device);
  google::protobuf::Struct Execute(const google::protobuf::Struct& request);

 private:
  SimEngine& engine_;
  std::mutex commands_;
};

}  // namespace eos_mujoco
