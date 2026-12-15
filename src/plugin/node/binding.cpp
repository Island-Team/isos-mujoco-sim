#include "binding.h"

#include <algorithm>
#include <cmath>
#include <memory>

namespace mujoco::node {
namespace {
DeviceKind kind_for_type(std::string_view type) {
  if (type == "eos.hardware.camera.device@v0.2" || type == "eos.hardware.camera.control@v0.2")
    return DeviceKind::Camera;
  if (type == "eos.hardware.base.device@v0.2" || type == "eos.hardware.base.normalized_axes@v0.2")
    return DeviceKind::Base;
  if (type == "eos.hardware.manipulator.device@v0.2" ||
      type == "eos.hardware.manipulator.normalized_cartesian@v0.2")
    return DeviceKind::Manipulator;
  if (type == "eos.hardware.gripper.binary@v0.2") return DeviceKind::Gripper;
  if (type == "eos.hardware.torso.normalized_axes@v0.2") return DeviceKind::Torso;
  return DeviceKind::Unknown;
}

bool strict_health_impl(isos_node_handle* node) {
  Struct reply;
  std::vector<unsigned char> payload;
  Struct health;
  if (node->camera_control_only && node->service_instance != "robocasa")
    (*health.mutable_fields())["camera_control_only"].set_bool_value(true);
  if (!exchange(node, "health", &reply, &payload, &health) || !payload.empty() ||
      string_field(reply, "version") != "2.0.0")
    return false;
  auto* accepted = field(reply, "accepted");
  auto* features = field(reply, "features");
  if (!accepted || accepted->kind_case() != Value::kBoolValue || !accepted->bool_value() ||
      !features || features->kind_case() != Value::kListValue)
    return false;
  if (!node->manifest_digest.empty() &&
      string_field(reply, "manifest_digest") != node->manifest_digest)
    return false;
  const auto generation = string_field(reply, "generation_id");
  if (!generation.empty()) {
    if (!node->generation_id.empty() && node->generation_id != generation) return false;
    node->generation_id = generation;
  }
  for (const auto& item : features->list_value().values())
    if (item.kind_case() == Value::kStringValue && item.string_value() == "strict-socket-v1")
      return true;
  return false;
}
}  // namespace

std::unique_ptr<isos_node_handle> bind(const std::uint8_t* config, std::size_t length) {
  Struct document;
  if (!parse(config, length, &document)) return nullptr;
  const Struct* instance = object_field(document, "instance");
  if (!instance) instance = &document;
  const Value* output_limit = field(*instance, "max_output_bytes");
  const Struct* profile = object_field(*instance, "node");
  if (profile) instance = profile;
  const Struct* adapter = object_field(*instance, "adapter");
  const Struct* settings = adapter ? object_field(*adapter, "settings") : nullptr;
  if (!settings) settings = object_field(document, "settings");
  if (!settings) return nullptr;
  auto node = std::make_unique<isos_node_handle>();
  if (output_limit) {
    if (output_limit->kind_case() != Value::kNumberValue ||
        !std::isfinite(output_limit->number_value()) || output_limit->number_value() < 1 ||
        std::trunc(output_limit->number_value()) != output_limit->number_value() ||
        output_limit->number_value() > 9007199254740991.0)
      return nullptr;
    node->max_output_bytes =
        std::min(node->max_output_bytes, static_cast<std::size_t>(output_limit->number_value()));
  }
  node->profile = *instance;
  if (const auto* package = object_field(*instance, "package")) {
    const auto version = string_field(*package, "version");
    node->legacy_contract = version == "0.2.0" || version == "0.2.1" || version == "0.2.2" ||
                            version == "0.2.3" || version == "0.2.4" || version == "0.2.5" ||
                            version == "0.2.6" || version == "0.2.7";
  }
  node->socket = string_field(*settings, "socket_path");
  if (node->socket.empty()) node->socket = string_field(document, "service_endpoint");
  node->device = string_field(*settings, "simulator_node");
  if (node->device.empty()) node->device = string_field(*settings, "device_id");
  const auto type = string_field(*instance, "node_type");
  node->kind = kind_for_type(type);
  node->camera_control_only = type == "eos.hardware.camera.control@v0.2";
  if (node->kind == DeviceKind::Camera) {
    if (const auto* values = object_field(*instance, "settings")) {
      if (const auto* encoding = field(*values, "frame_encoding")) {
        if (encoding->kind_case() != Value::kStringValue ||
            (encoding->string_value() != "jpeg" && encoding->string_value() != "rgb8"))
          return nullptr;
        node->rgb_frame = encoding->string_value() == "rgb8";
      }
      if (const auto* quality = field(*values, "jpeg_quality")) {
        if (quality->kind_case() != Value::kNumberValue ||
            !std::isfinite(quality->number_value()) || quality->number_value() < 1 ||
            quality->number_value() > 100 ||
            std::trunc(quality->number_value()) != quality->number_value())
          return nullptr;
        node->jpeg_quality = static_cast<int>(quality->number_value());
      }
    }
  }
  node->run_id = string_field(document, "run_id");
  node->revision = string_field(document, "revision");
  node->generation_id = string_field(document, "generation_id");
  node->service_instance = string_field(*settings, "service_instance");
  node->manifest_digest = string_field(*settings, "robot_manifest_digest");
  if ((node->rgb_frame && node->service_instance != "robocasa") ||
      node->socket.empty() || node->device.empty() || node->kind == DeviceKind::Unknown)
    return nullptr;
  return node;
}
int32_t start_impl(isos_node_handle* node) {
  if (!node) return -1;
  std::lock_guard lock(node->mutex);
  if (node->stopped || !strict_health_impl(node)) return -1;
  node->started = true;
  return 0;
}
int32_t health_impl(isos_node_handle* node) {
  if (!node) return -1;
  std::lock_guard lock(node->mutex);
  return node->started && !node->stopped && strict_health_impl(node) ? 1 : -1;
}
}  // namespace mujoco::node
