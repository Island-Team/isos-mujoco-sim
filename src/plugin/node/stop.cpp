#include <google/protobuf/util/json_util.h>

#include "binding.h"
#include "capture.h"

namespace mujoco::node {
int32_t stop_impl(isos_node_handle* node) {
  if (!node) return -1;
  std::lock_guard lock(node->mutex);
  node->stopped = true;
  node->started = false;
  return 0;
}

int32_t stop_managed(isos_node_handle* node, const std::uint8_t* bytes, std::size_t length,
                     const isos_node_host_v2& host, CameraCapture* capture) {
  if (!node) return -1;
  Struct fence;
  if (!parse(bytes, length, &fence) || string_field(fence, "run_id") != node->run_id) return -1;
  if (!node->revision.empty() && string_field(fence, "revision") != node->revision) return -1;
  // An invalid fence must leave capture running. Join before taking the
  // device lock, which may still be held by a blocked camera exchange.
  if (capture) capture->stop();
  std::lock_guard lock(node->mutex);
  Struct proof;
  set(&proof, "run_id", node->run_id);
  set(&proof, "revision", node->revision);
  set(&proof, "generation_id", node->generation_id);
  set(&proof, "outcome", "unknown");
  auto command_id = string_field(fence, "command_id");
  if (command_id.empty()) {
    const auto epoch = field(fence, "stop_epoch");
    if (epoch && epoch->kind_case() == Value::kNumberValue)
      command_id = node->run_id +
                   ":stop:" + std::to_string(static_cast<std::uint64_t>(epoch->number_value()));
    else if (epoch && epoch->kind_case() == Value::kStringValue)
      command_id = node->run_id + ":stop:" + epoch->string_value();
  }
  if (node->kind != DeviceKind::Camera && !command_id.empty()) {
    const auto stop_socket = node->socket + ".stop";
    Struct request;
    set(&request, "command_id", command_id);
    set(&request, "generation_id", node->generation_id);
    Struct reply;
    std::vector<unsigned char> binary;
    const bool success =
        exchange(node, "stop", &reply, &binary, &request, false, stop_socket) && binary.empty() &&
        string_field(reply, "base_stop") == "stopped" &&
        string_field(reply, "arm_stop") == "stopped" &&
        string_field(reply, "gripper_stop") == "stopped" &&
        (node->service_instance != "robocasa" || string_field(reply, "torso_stop") == "stopped");
    if (success) set(&proof, "outcome", "stopped");
    set(&proof, "base_stop", string_field(reply, "base_stop"));
    set(&proof, "arm_stop", string_field(reply, "arm_stop"));
    set(&proof, "gripper_stop", string_field(reply, "gripper_stop"));
    if (node->service_instance == "robocasa")
      set(&proof, "torso_stop", string_field(reply, "torso_stop"));
    Struct* actuators = (*proof.mutable_fields())["actuators"].mutable_struct_value();
    set(actuators, "base", string_field(reply, "base_stop"));
    set(actuators, "manipulator", string_field(reply, "arm_stop"));
    set(actuators, "gripper", string_field(reply, "gripper_stop"));
    if (node->service_instance == "robocasa")
      set(actuators, "torso", string_field(reply, "torso_stop"));
    set(&proof, "stop_epoch", string_field(reply, "stop_epoch"));
  } else if (node->kind == DeviceKind::Camera) {
    set(&proof, "outcome", "stopped");
  }
  node->stopped = true;
  node->started = false;
  std::string json;
  if (!google::protobuf::util::MessageToJsonString(proof, &json).ok() || json.size() > 16384)
    return -1;
  const auto emitted = host.stop_proof(
      host.context, reinterpret_cast<const std::uint8_t*>(json.data()), json.size());
  return emitted == 0 && string_field(proof, "outcome") == "stopped" ? 0 : -1;
}
}  // namespace mujoco::node
