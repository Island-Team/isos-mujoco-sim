
#include <algorithm>
#include <cmath>

#include "binding.h"

namespace mujoco::node {
namespace {
bool exact_fields(const Struct& object, const std::vector<std::string>& names) {
  if (object.fields_size() != static_cast<int>(names.size())) return false;
  for (const auto& name : names)
    if (!field(object, name.c_str())) return false;
  return true;
}
bool number(const Struct& object, const char* name, double* result) {
  const auto* value = field(object, name);
  if (!value || value->kind_case() != Value::kNumberValue || !std::isfinite(value->number_value()))
    return false;
  *result = value->number_value();
  return true;
}
bool standard_command(isos_node_handle* node, const Struct& payload, bool mode, bool twist,
                      Struct* request) {
  const bool robocasa = node->service_instance == "robocasa";
  if (mode) {
    const auto value = string_field(payload, "mode");
    if (!exact_fields(payload, {"mode"}) || (value != "0" && value != "1")) return false;
    set(request, "values", value == "1" ? 1.0 : 0.0);
    set(request, "control_mode", "mode");
    return true;
  }
  if (node->kind == DeviceKind::Gripper) {
    const auto action = string_field(payload, "action");
    if (!exact_fields(payload, {"action"}) || (action != "open" && action != "close")) return false;
    (*request->mutable_fields())[robocasa ? "values" : "close"].set_bool_value(action == "close");
    return true;
  }
  const auto* movement = object_field(node->profile, "movement");
  const auto* limits = movement ? object_field(*movement, "limits") : nullptr;
  if (!limits) return false;
  auto bounded = [&](const char* key, double value) {
    double maximum;
    return number(*limits, key, &maximum) && maximum > 0 && std::abs(value) <= maximum;
  };
  auto lease_valid = [&]() {
    double lease;
    return number(payload, "lease_ms", &lease) && lease >= 1 && lease <= 1000 &&
           std::floor(lease) == lease && bounded("max_velocity_lease_ms", lease);
  };
  if (robocasa && !twist) {
    if (!exact_fields(payload, {"axes", "lease_ms"}) || !lease_valid()) return false;
    (*request->mutable_fields())["lease_ms"] = *field(payload, "lease_ms");
    const auto* axes = object_field(payload, "axes");
    const std::vector<std::string> names =
        node->kind == DeviceKind::Base ? std::vector<std::string>{"x", "y", "yaw"}
        : node->kind == DeviceKind::Torso
            ? std::vector<std::string>{"lift"}
            : std::vector<std::string>{"dx", "dy", "dz", "droll", "dpitch", "dyaw"};
    if (!axes || !exact_fields(*axes, names)) return false;
    for (std::size_t i = 0; i < names.size(); ++i) {
      double value;
      if (!number(*axes, names[i].c_str(), &value) || std::abs(value) > 1) return false;
      if (node->kind == DeviceKind::Manipulator) {
        auto* arm = (*request->mutable_fields())["values"].mutable_struct_value();
        (*arm->mutable_fields())[i < 3 ? "position" : "rotation"]
            .mutable_list_value()
            ->add_values()
            ->set_number_value(value);
      } else {
        (*request->mutable_fields())["values"].mutable_list_value()->add_values()->set_number_value(
            value);
      }
    }
    return true;
  }
  if (node->kind == DeviceKind::Base) {
    const auto* lease = field(payload, "lease_ms");
    if ((lease ? !exact_fields(payload,
                               {"frame_id", "vx_m_s", "vy_m_s", "yaw_rate_rad_s", "lease_ms"}) ||
                     !lease_valid()
               : !twist ||
                     !exact_fields(payload, {"frame_id", "vx_m_s", "vy_m_s", "yaw_rate_rad_s"})) ||
        string_field(payload, "frame_id").empty() ||
        string_field(payload, "frame_id") != string_field(node->profile, "frame_id"))
      return false;
    double x, y, yaw;
    if (!number(payload, "vx_m_s", &x) || !number(payload, "vy_m_s", &y) ||
        !number(payload, "yaw_rate_rad_s", &yaw) || !bounded("max_linear_m_s", std::hypot(x, y)) ||
        !bounded("max_angular_rad_s", yaw))
      return false;
    if (twist) {
      auto* values = (*request->mutable_fields())["values"].mutable_list_value();
      for (double value : {x, y, yaw}) values->add_values()->set_number_value(value);
      set(request, "control_mode", "twist");
      if (lease) {
        (*request->mutable_fields())["lease_ms"] = *lease;
      } else {
        double max_hold;
        if (!number(*limits, "max_velocity_lease_ms", &max_hold) || max_hold < 1 ||
            std::floor(max_hold) != max_hold)
          return false;
        set(request, "max_hold_ms", std::min(1000.0, max_hold));
      }
      return true;
    }
    set(request, "linear_x_m_s", x);
    set(request, "linear_y_m_s", y);
    set(request, "angular_z_rad_s", yaw);
    (*request->mutable_fields())["valid_for_ms"] = *lease;
    return true;
  }
  if (node->kind == DeviceKind::Manipulator) {
    if (!exact_fields(payload, {"joint_names", "position_rad"})) return false;
    const auto* names = field(payload, "joint_names");
    const auto* selected = field(node->profile, "joint_names");
    const auto* positions = field(payload, "position_rad");
    if (!names || !selected || !positions || names->kind_case() != Value::kListValue ||
        selected->kind_case() != Value::kListValue || positions->kind_case() != Value::kListValue ||
        names->list_value().values_size() != 6 || selected->list_value().values_size() != 6 ||
        positions->list_value().values_size() != 6)
      return false;
    for (int i = 0; i < 6; ++i) {
      const auto& name = names->list_value().values(i);
      const auto& expected = selected->list_value().values(i);
      const auto& value = positions->list_value().values(i);
      if (name.kind_case() != Value::kStringValue || expected.kind_case() != Value::kStringValue ||
          name.string_value().empty() || name.string_value() != expected.string_value() ||
          value.kind_case() != Value::kNumberValue || !std::isfinite(value.number_value()) ||
          !bounded("max_joint_position_rad", value.number_value()))
        return false;
    }
    (*request->mutable_fields())["joint_positions_rad"] = *positions;
    return true;
  }
  return false;
}
}  // namespace

int32_t command_impl(isos_node_handle* node, const std::uint8_t* bytes, std::size_t length) {
  if (!node) return -1;
  std::lock_guard lock(node->mutex);
  if (!node->started || node->stopped) return -1;
  Struct admitted;
  if (!parse(bytes, length, &admitted) || string_field(admitted, "command_id").empty() ||
      string_field(admitted, "run_id") != node->run_id)
    return -1;
  if (!node->revision.empty() && string_field(admitted, "revision") != node->revision) return -1;
  const Struct* payload = object_field(admitted, "payload");
  if (!payload) return -1;
  const char* operation = node->service_instance == "robocasa"    ? "command"
                          : node->kind == DeviceKind::Base        ? "base_move"
                          : node->kind == DeviceKind::Manipulator ? "manipulator_move"
                          : node->kind == DeviceKind::Gripper     ? "gripper_move"
                                                                  : nullptr;
  if (!operation) return -1;
  Struct request;
  auto copy_required = [&](const char* name) {
    const auto* value = field(*payload, name);
    if (!value) return false;
    (*request.mutable_fields())[name] = *value;
    return true;
  };
  const auto port = string_field(admitted, "port");
  const bool mode_command = node->service_instance == "robocasa" &&
                            node->kind == DeviceKind::Manipulator && port == "mode";
  const bool pose_command = node->service_instance != "robocasa" &&
                            node->kind == DeviceKind::Manipulator && port == "pose" &&
                            !node->legacy_contract;
  const bool twist_command = node->service_instance == "robocasa" &&
                             node->kind == DeviceKind::Base && port == "twist" &&
                             !node->legacy_contract;
  if (!port.empty() && port != "command" && !mode_command && !pose_command && !twist_command)
    return -1;
  if (pose_command) {
    operation = "manipulator_pose";
    *(*request.mutable_fields())["payload"].mutable_struct_value() = *payload;
  } else if (!node->legacy_contract) {
    if (!standard_command(node, *payload, mode_command, twist_command, &request)) return -1;
  } else if (node->service_instance == "robocasa") {
    if (mode_command) {
      const auto* mode = field(*payload, "mode");
      if (!mode || mode->kind_case() != Value::kNumberValue ||
          (mode->number_value() != 0 && mode->number_value() != 1))
        return -1;
      (*request.mutable_fields())["values"] = *mode;
      set(&request, "control_mode", "mode");
    } else if (node->kind == DeviceKind::Gripper) {
      const auto* close = field(*payload, "close");
      if (!close || close->kind_case() != Value::kBoolValue) return -1;
      (*request.mutable_fields())["values"] = *close;
    } else {
      const Struct* axes = object_field(*payload, "axes");
      if (!axes) return -1;
      const std::vector<std::string> names =
          node->kind == DeviceKind::Base ? std::vector<std::string>{"x", "y", "yaw"}
          : node->kind == DeviceKind::Torso
              ? std::vector<std::string>{"lift"}
              : std::vector<std::string>{"dx", "dy", "dz", "droll", "dpitch", "dyaw"};
      std::vector<Value> values;
      for (const auto& name : names) {
        const auto* value = field(*axes, name.c_str());
        if (!value || value->kind_case() != Value::kNumberValue ||
            !std::isfinite(value->number_value()) || std::abs(value->number_value()) > 1)
          return -1;
        values.push_back(*value);
      }
      if (node->kind == DeviceKind::Manipulator) {
        Struct* arm = (*request.mutable_fields())["values"].mutable_struct_value();
        for (int i = 0; i < 6; ++i)
          (*arm->mutable_fields())[i < 3 ? "position" : "rotation"]
              .mutable_list_value()
              ->add_values()
              ->CopyFrom(values[i]);
      } else {
        auto* list = (*request.mutable_fields())["values"].mutable_list_value();
        for (const auto& value : values) list->add_values()->CopyFrom(value);
      }
    }
  } else {
    const std::vector<const char*> names =
        node->kind == DeviceKind::Base ? std::vector<const char*>{"linear_x_m_s", "linear_y_m_s",
                                                                  "angular_z_rad_s", "valid_for_ms"}
        : node->kind == DeviceKind::Manipulator ? std::vector<const char*>{"joint_positions_rad"}
                                                : std::vector<const char*>{"close"};
    for (const auto* name : names)
      if (!copy_required(name)) return -1;
  }
  set(&request, "command_id", string_field(admitted, "command_id"));
  set(&request, "generation_id", node->generation_id);
  const auto epoch = string_field(admitted, "stop_epoch");
  if (epoch.empty() && node->service_instance != "robocasa") return -1;
  set(&request, "stop_epoch", epoch);
  Struct reply;
  std::vector<unsigned char> binary;
  if (!exchange(node, operation, &reply, &binary, &request, true) || !binary.empty() ||
      string_field(reply, "version") != "2.0.0")
    return -1;
  const auto* accepted = field(reply, "accepted");
  if (field(reply, "ok")->bool_value()) {
    if (!accepted || accepted->kind_case() != Value::kBoolValue || !accepted->bool_value())
      return -1;
  } else {
    const auto* error = field(reply, "error");
    if ((accepted && (accepted->kind_case() != Value::kBoolValue || accepted->bool_value())) ||
        !error || error->kind_case() != Value::kStructValue ||
        string_field(error->struct_value(), "code").empty() ||
        string_field(error->struct_value(), "message").empty())
      return -1;
    (*reply.mutable_fields())["accepted"].set_bool_value(false);
    set(&reply, "status", "failed");
  }
  Struct output;
  set(&output, "port", "command_result");
  *(*output.mutable_fields())["payload"].mutable_struct_value() = reply;
  return emit_output(node, output, 65536);
}
}  // namespace mujoco::node
