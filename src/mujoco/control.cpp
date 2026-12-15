#include "control.h"

#include <google/protobuf/stubs/strutil.h>

#include <cmath>
#include <iterator>
#include <stdexcept>
#include <string_view>

namespace eos_mujoco {
namespace {
using google::protobuf::Struct;
using google::protobuf::Value;

const Value& Required(const Struct& object, const char* name, Value::KindCase kind) {
  const auto found = object.fields().find(name);
  if (found == object.fields().end() || found->second.kind_case() != kind)
    throw std::invalid_argument(std::string("invalid or missing ") + name);
  return found->second;
}

double Number(const Value& value) {
  if (value.kind_case() != Value::kNumberValue || !std::isfinite(value.number_value()))
    throw std::invalid_argument("expected a finite number");
  return value.number_value();
}

void Fields(const Struct& object, int count) {
  if (object.fields_size() != count) throw std::invalid_argument("unexpected fields");
}

Struct Result(bool success, const std::string& code = {}, const std::string& message = {}) {
  Struct result;
  (*result.mutable_fields())["ok"].set_bool_value(success);
  (*result.mutable_fields())["accepted"].set_bool_value(success);
  (*result.mutable_fields())["status"].set_string_value(success ? "succeeded" : "failed");
  if (!success) {
    auto* error = (*result.mutable_fields())["error"].mutable_struct_value()->mutable_fields();
    (*error)["code"].set_string_value(code);
    (*error)["message"].set_string_value(message);
  }
  return result;
}

Command ParseCommand(const Struct& request) {
  const auto& type = Required(request, "type", Value::kStringValue).string_value();
  Fields(request, 2);
  const auto& payload = Required(request, "payload", Value::kStructValue).struct_value();
  Command command{};
  if (type == "joint_position_command@v0.2") {
    command.type = Command::Type::ArmMoveJ;
    Fields(payload, 2);
    const auto& names = Required(payload, "joint_names", Value::kListValue).list_value();
    const auto& positions = Required(payload, "position_rad", Value::kListValue).list_value();
    const auto& expected = SimEngine::ArmJointNames();
    if (names.values_size() != std::ssize(expected) ||
        positions.values_size() != std::ssize(expected))
      throw std::invalid_argument("expected six joint names and positions");
    for (int i = 0; i < names.values_size(); ++i) {
      if (names.values(i).string_value() != expected[i])
        throw std::invalid_argument("joint names must match the simulator arm order");
      command.values[i] = Number(positions.values(i));
    }
  } else if (type == kEndEffectorPoseCommand) {
    return ParseEndEffectorPose(payload);
  } else if (type == "base_twist_command@v0.2") {
    command.type = Command::Type::BaseDrive;
    Fields(payload, 5);
    if (Required(payload, "frame_id", Value::kStringValue).string_value() != "base_link")
      throw std::invalid_argument("base twist requires frame_id base_link");
    command.values[0] = Number(Required(payload, "vx_m_s", Value::kNumberValue));
    command.values[1] = Number(Required(payload, "vy_m_s", Value::kNumberValue));
    command.values[2] = Number(Required(payload, "yaw_rate_rad_s", Value::kNumberValue));
    const auto lease = Number(Required(payload, "lease_ms", Value::kNumberValue));
    if (lease < 1 || lease > 1000 || std::trunc(lease) != lease)
      throw std::invalid_argument("lease_ms must be an integer in 1..1000");
    command.values[3] = lease / 1000;
  } else if (type == "gripper_binary_command@v0.2") {
    command.type = Command::Type::GripperMove;
    Fields(payload, 1);
    const auto& action = Required(payload, "action", Value::kStringValue).string_value();
    if (action != "open" && action != "close")
      throw std::invalid_argument("gripper action must be open or close");
    command.close = action == "close";
  } else if (type == kGripperPositionCommand) {
    command.type = Command::Type::GripperMove;
    Fields(payload, 1);
    const double opening = Number(Required(payload, "opening_percent", Value::kNumberValue));
    if (opening < 0 || opening > 100)
      throw std::out_of_range("opening_percent must be in 0..100");
    command.opening_percent = opening;
  } else {
    throw std::invalid_argument("unsupported command datatype");
  }
  return command;
}

}  // namespace

std::string HardwareCommandErrorMessage(std::string_view code) {
  if (code == "unreachable") return "no joint solution reaches the requested end-effector target";
  if (code == "invalid_pose") return "orientation_quat_xyzw must be a unit quaternion";
  if (code == "timeout") return "the actuator did not reach its target before the deadline";
  if (code == "out_of_range") return "command exceeds the loaded scene limits";
  if (code == "interrupted" || code == "command_interrupted") return "command was interrupted";
  if (code == "unsupported") return "the selected scene does not support this command";
  return "the simulator could not complete the command";
}

Command ParseEndEffectorPose(const Struct& payload) {
  Command command{Command::Type::ArmMovePose};
  const auto& reference = Required(payload, "reference", Value::kStringValue).string_value();
  command.relative_pose = reference == "relative";
  if (!command.relative_pose && reference != "absolute")
    throw std::invalid_argument("reference must be absolute or relative");
  Fields(payload, command.relative_pose ? 3 : 4);
  if (!command.relative_pose &&
      Required(payload, "frame_id", Value::kStringValue).string_value() != "robot_base")
    throw std::invalid_argument("absolute pose requires frame_id robot_base");
  const auto& position = Required(payload, "position_m", Value::kListValue).list_value();
  const auto& orientation =
      Required(payload, "orientation_quat_xyzw", Value::kListValue).list_value();
  if (position.values_size() != 3 || orientation.values_size() != 4)
    throw std::invalid_argument("expected three position and four quaternion components");
  for (int i = 0; i < 3; ++i) command.values[i] = Number(position.values(i));
  for (int i = 0; i < 4; ++i) command.values[i + 3] = Number(orientation.values(i));
  if (std::hypot(command.values[0], command.values[1], command.values[2]) >
      kEndEffectorTranslationLimitM)
    throw std::out_of_range("pose translation exceeds 2 metres");
  return command;
}

Struct DevControl::Observe(std::string_view device) {
  const bool car = engine_.SceneProfile() == "eos_benchmark_car_navigation_v1";
  if ((car && (device == "arm-0" || device == "gripper-0" || device == "arm-pose" ||
               device == kObjectPoseDevice)) ||
      (device != "cam-0" && device != "base-0" && device != "arm-0" && device != "gripper-0" &&
       device != "arm-pose" && device != kObjectPoseDevice))
    return Result(false, "device_unavailable", "observation is unavailable in the selected scene");

  Struct observation;
  auto* fields = observation.mutable_fields();
  auto* payload = (*fields)["payload"].mutable_struct_value()->mutable_fields();
  auto* sample = (*payload)["sample"].mutable_struct_value()->mutable_fields();
  (*sample)["clock"].set_string_value("simulation");
  if (device == "cam-0") {
    const auto frame = engine_.RenderCamera();
    if (frame.jpeg.empty()) return Result(false, "device_unavailable", "camera rendering failed");
    (*fields)["type"].set_string_value("image_frame@v0.2");
    (*sample)["frame_id"].set_string_value("cam-0");
    (*sample)["source_time_ns"].set_number_value(frame.timestamp_ns);
    (*sample)["sequence"].set_number_value(frame.sequence);
    (*payload)["width_px"].set_number_value(frame.width);
    (*payload)["height_px"].set_number_value(frame.height);
    (*payload)["encoding"].set_string_value("jpeg");
    std::string encoded;
    google::protobuf::Base64Escape(
        std::string(reinterpret_cast<const char*>(frame.jpeg.data()), frame.jpeg.size()), &encoded);
    (*payload)["data"].set_string_value(encoded);
    return observation;
  }
  const auto state = engine_.GetSnapshot();
  (*sample)["source_time_ns"].set_number_value(std::round(state.simulation_time_s * 1e9));
  (*sample)["sequence"].set_number_value(state.sequence);
  if (device == "base-0") {
    (*fields)["type"].set_string_value("base_state@v0.2");
    (*sample)["frame_id"].set_string_value("world");
    (*payload)["x_m"].set_number_value(state.base_pose[0]);
    (*payload)["y_m"].set_number_value(state.base_pose[1]);
    (*payload)["yaw_rad"].set_number_value(state.base_pose[2]);
    (*payload)["vx_m_s"].set_number_value(state.base_velocity[0]);
    (*payload)["vy_m_s"].set_number_value(state.base_velocity[1]);
    (*payload)["yaw_rate_rad_s"].set_number_value(state.base_velocity[2]);
  } else if (device == "gripper-0") {
    (*fields)["type"].set_string_value("gripper_state@v0.2");
    (*sample)["frame_id"].set_string_value("gripper-0");
    auto* channel = (*payload)["channels"]
                        .mutable_list_value()
                        ->add_values()
                        ->mutable_struct_value()
                        ->mutable_fields();
    (*channel)["name"].set_string_value("opening");
    (*channel)["value"].set_number_value(state.gripper_position_pct);
    (*channel)["unit"].set_string_value("%");
  } else if (device == kObjectPoseDevice) {
    // dev-only simulator-state observation: live world poses of all free bodies.
    // Deliberately separate from the owner-only benchmark RPC ground truth.
    (*fields)["type"].set_string_value(kObjectPoseState);
    (*sample)["frame_id"].set_string_value("world");
    auto* objects = (*payload)["objects"].mutable_list_value();
    for (const auto& object : engine_.ObservedObjects()) {
      auto* entry = objects->add_values()->mutable_struct_value()->mutable_fields();
      (*entry)["name"].set_string_value(object.name);
      auto* position = (*entry)["position_m"].mutable_list_value();
      for (double value : object.position_m) position->add_values()->set_number_value(value);
    }
  } else {
    (*sample)["frame_id"].set_string_value("robot_base");
    const auto array = [&](const char* name, const auto& values) {
      auto* list = (*payload)[name].mutable_list_value();
      for (double value : values) list->add_values()->set_number_value(value);
    };
    if (device == "arm-pose") {
      (*fields)["type"].set_string_value("pose_state@v0.2");
      array("position_m", state.ee_position);
      array("orientation_xyzw", state.ee_orientation_xyzw);
    } else {
      (*fields)["type"].set_string_value("joint_state@v0.2");
      auto* names = (*payload)["joint_names"].mutable_list_value();
      for (const char* name : SimEngine::ArmJointNames())
        names->add_values()->set_string_value(name);
      array("position_rad", state.joint_positions_rad);
      array("velocity_rad_s", state.joint_velocities_rad_s);
    }
  }
  return observation;
}

Struct DevControl::Execute(const Struct& request) {
  Command command{};
  try {
    command = ParseCommand(request);
  } catch (const std::invalid_argument& error) {
    return Result(false, "invalid_command", error.what());
  } catch (const std::out_of_range& error) {
    return Result(false, "out_of_range", error.what());
  }
  std::unique_lock lock(commands_, std::try_to_lock);
  if (!lock) return Result(false, "command_in_progress", "another command is executing");
  CommandResult outcome;
  try {
    outcome = engine_.Execute(command);
  } catch (const std::exception&) {
    return Result(false, "outcome_unknown",
                  "the simulator could not establish the command outcome");
  }
  auto reply =
      Result(outcome.accepted, outcome.error_code, HardwareCommandErrorMessage(outcome.error_code));
  (*reply.mutable_fields())["timestamp_ns"].set_number_value(outcome.timestamp_ns);
  (*reply.mutable_fields())["sequence"].set_number_value(outcome.sequence);
  return reply;
}
}  // namespace eos_mujoco
