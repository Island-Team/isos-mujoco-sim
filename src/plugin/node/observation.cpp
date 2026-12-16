#include <google/protobuf/stubs/strutil.h>
#include <google/protobuf/util/json_util.h>
#include <jpeglib.h>

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <unordered_set>

#include "binding.h"
#include "capture.h"

namespace mujoco::node {
namespace {
std::vector<unsigned char> encode_jpeg(const std::vector<unsigned char>& rgb, int width, int height,
                                       int quality) {
  jpeg_compress_struct jpeg{};
  jpeg_error_mgr error{};
  jpeg.err = jpeg_std_error(&error);
  jpeg_create_compress(&jpeg);
  unsigned char* output = nullptr;
  unsigned long output_size = 0;
  jpeg_mem_dest(&jpeg, &output, &output_size);
  jpeg.image_width = width;
  jpeg.image_height = height;
  jpeg.input_components = 3;
  jpeg.in_color_space = JCS_RGB;
  jpeg_set_defaults(&jpeg);
  jpeg_set_quality(&jpeg, quality, TRUE);
  jpeg_start_compress(&jpeg, TRUE);
  while (jpeg.next_scanline < jpeg.image_height) {
    JSAMPROW row =
        const_cast<JSAMPROW>(rgb.data() + static_cast<std::size_t>(jpeg.next_scanline) * width * 3);
    jpeg_write_scanlines(&jpeg, &row, 1);
  }
  jpeg_finish_compress(&jpeg);
  std::vector<unsigned char> encoded(output, output + output_size);
  jpeg_destroy_compress(&jpeg);
  std::free(output);
  return encoded;
}
}  // namespace

namespace {
int32_t observe_robocasa(isos_node_handle* node, CameraFrame* pending, std::stop_token stop) {
  Struct reply;
  std::vector<unsigned char> binary;
  if (!exchange(node, "observe", &reply, &binary, nullptr, false, {}, stop)) return -1;
  const Struct* values = object_field(reply, "values");
  const auto* sequence = field(reply, "sequence");
  const auto* timestamp = field(reply, "timestamp_ns");
  if ((!values && node->kind != DeviceKind::Camera) || !sequence || !timestamp ||
      sequence->kind_case() != Value::kNumberValue || timestamp->kind_case() != Value::kNumberValue)
    return -1;
  if (node->kind != DeviceKind::Camera && !binary.empty()) return -1;
  Struct envelope;
  set(&envelope, "port",
      node->kind == DeviceKind::Camera ? "frame"
      : node->legacy_contract          ? "state"
                                       : "observation");
  Struct* data = (*envelope.mutable_fields())["payload"].mutable_struct_value();
  Struct* sample = (*data->mutable_fields())["sample"].mutable_struct_value();
  if (!std::isfinite(timestamp->number_value()) || timestamp->number_value() < 0 ||
      !std::isfinite(sequence->number_value()) || sequence->number_value() < 0)
    return -1;
  set(sample, "source_time_ns", std::round(timestamp->number_value()));
  set(sample, "sequence",
      node->kind == DeviceKind::Camera ? static_cast<double>(node->frame_sequence + 1)
                                       : std::round(sequence->number_value()));
  const auto measurement_clock = field(reply, "clock") ? string_field(reply, "clock") : "monotonic";
  if (measurement_clock != "monotonic" && measurement_clock != "simulation" &&
      measurement_clock != "system")
    return -1;
  set(sample, "clock", measurement_clock);
  set(sample, "frame_id",
      node->kind == DeviceKind::Base                     ? "world"
      : !string_field(node->profile, "frame_id").empty() ? string_field(node->profile, "frame_id")
      : node->kind == DeviceKind::Base                   ? "world"
      : node->kind == DeviceKind::Manipulator            ? "robot_base"
                                                         : node->device);
  if (node->kind == DeviceKind::Base || node->kind == DeviceKind::Manipulator) {
    const char* position_key =
        node->kind == DeviceKind::Base ? "base_position" : "end_effector_position_relative";
    const char* rotation_key =
        node->kind == DeviceKind::Base ? "base_rotation" : "end_effector_rotation_relative";
    const auto* position = field(*values, position_key);
    const auto* rotation = field(*values, rotation_key);
    if (!position || !rotation || position->kind_case() != Value::kListValue ||
        rotation->kind_case() != Value::kListValue || position->list_value().values_size() != 3 ||
        rotation->list_value().values_size() != 4)
      return -1;
    double norm = 0;
    for (const auto& element : position->list_value().values())
      if (element.kind_case() != Value::kNumberValue || !std::isfinite(element.number_value()))
        return -1;
    for (const auto& element : rotation->list_value().values()) {
      if (element.kind_case() != Value::kNumberValue || !std::isfinite(element.number_value()))
        return -1;
      norm += element.number_value() * element.number_value();
    }
    if (std::abs(norm - 1.0) > 0.02) return -1;
    *(*data->mutable_fields())["position_m"].mutable_list_value() = position->list_value();
    *(*data->mutable_fields())["orientation_xyzw"].mutable_list_value() = rotation->list_value();
  } else if (node->kind == DeviceKind::Gripper || node->kind == DeviceKind::Torso) {
    const auto* channels = field(reply, "channels");
    if (channels && channels->kind_case() == Value::kListValue) {
      if (channels->list_value().values_size() < 1 ||
          channels->list_value().values_size() > (node->kind == DeviceKind::Gripper ? 32 : 64))
        return -1;
      std::unordered_set<std::string> names;
      for (const auto& value : channels->list_value().values()) {
        if (value.kind_case() != Value::kStructValue) return -1;
        const auto& item = value.struct_value();
        const auto name = string_field(item, "name");
        const auto unit = string_field(item, "unit");
        const auto* scalar = field(item, "value");
        if (name.empty() || name.size() > 64 || !names.insert(name).second ||
            (unit != "m" && unit != "rad") || !scalar ||
            scalar->kind_case() != Value::kNumberValue || !std::isfinite(scalar->number_value()))
          return -1;
      }
      *(*data->mutable_fields())["channels"].mutable_list_value() = channels->list_value();
    } else if (node->kind == DeviceKind::Gripper) {
      // Legacy private worker replies retain the fixed Panda finger channels.
      const auto* positions = field(*values, "gripper_qpos");
      if (!positions || positions->kind_case() != Value::kListValue ||
          positions->list_value().values_size() != 2)
        return -1;
      auto* output = (*data->mutable_fields())["channels"].mutable_list_value();
      for (int i = 0; i < 2; ++i) {
        const auto& value = positions->list_value().values(i);
        if (value.kind_case() != Value::kNumberValue || !std::isfinite(value.number_value()))
          return -1;
        Struct* channel = output->add_values()->mutable_struct_value();
        set(channel, "name", i == 0 ? "left_finger" : "right_finger");
        set(channel, "value", value.number_value());
        set(channel, "unit", "m");
      }
    } else
      return -1;
  } else if (node->kind == DeviceKind::Camera) {
    const auto* width_value = field(reply, "width_px");
    const auto* height_value = field(reply, "height_px");
    if (!width_value || !height_value || width_value->kind_case() != Value::kNumberValue ||
        height_value->kind_case() != Value::kNumberValue)
      return -1;
    const double width_number = width_value->number_value();
    const double height_number = height_value->number_value();
    if (std::floor(width_number) != width_number || std::floor(height_number) != height_number ||
        width_number < 64 || width_number > 2048 || height_number < 64 || height_number > 2048)
      return -1;
    const int width = static_cast<int>(width_number);
    const int height = static_cast<int>(height_number);
    if (binary.size() != static_cast<std::size_t>(width) * height * 3) return -1;
    set(data, "width_px", width);
    set(data, "height_px", height);
    if (node->rgb_frame) {
      if (4 * ((binary.size() + 2) / 3) > node->max_output_bytes) return -1;
      set(data, "encoding", "rgb8");
      google::protobuf::Base64Escape(
          google::protobuf::StringPiece(reinterpret_cast<const char*>(binary.data()),
                                        binary.size()),
          (*data->mutable_fields())["data"].mutable_string_value());
      CameraFrame frame;
      if (!google::protobuf::util::MessageToJsonString(envelope, &frame.json).ok() ||
          frame.json.size() > node->max_output_bytes)
        return -1;
      if (!pending) return frame.publish(node);
      *pending = std::move(frame);
      return 0;
    }
    set(data, "encoding", "jpeg");
    for (int quality = node->jpeg_quality; quality >= 1; quality /= 2) {
      const auto jpeg = encode_jpeg(binary, width, height, quality);
      if (jpeg.empty()) return -1;
      const auto base64_size = 4 * ((jpeg.size() + 2) / 3);
      if (base64_size > node->max_output_bytes) continue;

      google::protobuf::Base64Escape(
          google::protobuf::StringPiece(reinterpret_cast<const char*>(jpeg.data()), jpeg.size()),
          (*data->mutable_fields())["data"].mutable_string_value());
      std::string json;
      if (!google::protobuf::util::MessageToJsonString(envelope, &json).ok()) return -1;
      if (json.size() > node->max_output_bytes) continue;

      CameraFrame frame{std::move(json), quality};
      if (!pending) return frame.publish(node);
      *pending = std::move(frame);
      return 0;
    }
    return -1;
  } else
    return -1;
  return emit_output(node, envelope, node->max_output_bytes);
}

int32_t observe_native(isos_node_handle* node) {
  const char* op = node->kind == DeviceKind::Camera    ? "camera_capture"
                   : node->kind == DeviceKind::Base    ? "base_observe"
                   : node->kind == DeviceKind::Gripper ? "gripper_observe"
                                                       : "manipulator_observe";
  Struct reply;
  std::vector<unsigned char> payload;
  if (!exchange(node, op, &reply, &payload)) return -1;
  if (node->kind != DeviceKind::Camera && !payload.empty()) return -1;
  Struct envelope;
  set(&envelope, "port",
      node->kind == DeviceKind::Camera ? "frame"
      : node->legacy_contract          ? "state"
                                       : "observation");
  Struct* data = (*envelope.mutable_fields())["payload"].mutable_struct_value();
  const auto* time = field(reply, "timestamp_ns");
  const auto* sequence = field(reply, "sequence");
  if (!time || time->kind_case() != Value::kNumberValue || !sequence ||
      sequence->kind_case() != Value::kNumberValue)
    return -1;
  Struct* sample = (*data->mutable_fields())["sample"].mutable_struct_value();
  if (!std::isfinite(time->number_value()) || time->number_value() < 0 ||
      !std::isfinite(sequence->number_value()) || sequence->number_value() < 0)
    return -1;
  set(sample, "source_time_ns", std::round(time->number_value()));
  set(sample, "sequence",
      node->kind == DeviceKind::Camera ? static_cast<double>(node->frame_sequence + 1)
                                       : std::round(sequence->number_value()));
  set(sample, "clock", "simulation");
  set(sample, "frame_id",
      node->legacy_contract                   ? node->device
      : node->kind == DeviceKind::Base        ? "world"
      : node->kind == DeviceKind::Manipulator ? string_field(node->profile, "frame_id")
                                              : node->device);
  if (node->kind == DeviceKind::Camera) {
    const auto* width = field(reply, "width_px");
    const auto* height = field(reply, "height_px");
    const auto* size = field(reply, "rgb_length");
    if (!width || !height || !size || width->kind_case() != Value::kNumberValue ||
        height->kind_case() != Value::kNumberValue || size->kind_case() != Value::kNumberValue ||
        size->number_value() != payload.size() || string_field(reply, "format") != "jpeg")
      return -1;
    set(data, "width_px", width->number_value());
    set(data, "height_px", height->number_value());
    set(data, "encoding", "jpeg");
    std::string encoded;
    google::protobuf::Base64Escape(
        std::string(reinterpret_cast<const char*>(payload.data()), payload.size()), &encoded);
    set(data, "data", encoded);
  } else {
    auto copy_number = [&](const char* from, const char* to) {
      const auto* value = field(reply, from);
      if (!value || value->kind_case() != Value::kNumberValue) return false;
      set(data, to, value->number_value());
      return true;
    };
    if (node->kind == DeviceKind::Gripper) {
      const auto* opening = field(reply, "opening_percent");
      if (!opening || opening->kind_case() != Value::kNumberValue) return -1;
      auto* channel = (*data->mutable_fields())["channels"]
                          .mutable_list_value()
                          ->add_values()
                          ->mutable_struct_value();
      set(channel, "name", "opening");
      set(channel, "value", opening->number_value());
      set(channel, "unit", "%");
    } else if (node->kind == DeviceKind::Base) {
      auto* position = field(reply, "position_m");
      auto* velocity = field(reply, "linear_velocity_m_s");
      if (!position || !velocity || position->kind_case() != Value::kListValue ||
          velocity->kind_case() != Value::kListValue || position->list_value().values_size() != 2 ||
          velocity->list_value().values_size() != 2)
        return -1;
      const auto& p = position->list_value().values();
      const auto& v = velocity->list_value().values();
      if (p[0].kind_case() != Value::kNumberValue || p[1].kind_case() != Value::kNumberValue ||
          v[0].kind_case() != Value::kNumberValue || v[1].kind_case() != Value::kNumberValue)
        return -1;
      set(data, "x_m", p[0].number_value());
      set(data, "y_m", p[1].number_value());
      set(data, "vx_m_s", v[0].number_value());
      set(data, "vy_m_s", v[1].number_value());
      if (!copy_number("yaw_rad", "yaw_rad") ||
          !copy_number("angular_velocity_rad_s", "yaw_rate_rad_s"))
        return -1;
    } else {
      const auto* positions = field(reply, "joint_positions_rad");
      const auto* velocities = field(reply, "joint_velocities_rad_s");
      if (!positions || !velocities || positions->kind_case() != Value::kListValue ||
          velocities->kind_case() != Value::kListValue ||
          positions->list_value().values_size() != 6 || velocities->list_value().values_size() != 6)
        return -1;
      static constexpr const char* names[] = {"shoulder_pan_joint", "shoulder_lift_joint",
                                              "elbow_joint",        "wrist_1_joint",
                                              "wrist_2_joint",      "wrist_3_joint"};
      auto* joints = (*data->mutable_fields())["joint_names"].mutable_list_value();
      for (const auto* name : names) joints->add_values()->set_string_value(name);
      *(*data->mutable_fields())["position_rad"].mutable_list_value() = positions->list_value();
      *(*data->mutable_fields())["velocity_rad_s"].mutable_list_value() = velocities->list_value();
    }
  }
  const auto emitted = emit_output(node, envelope, node->max_output_bytes);
  if (emitted != 0) return emitted;
  if (node->kind == DeviceKind::Camera) ++node->frame_sequence;
  if (node->kind == DeviceKind::Manipulator && !node->legacy_contract) {
    const auto* position = field(reply, "end_position_m");
    const auto* orientation = field(reply, "end_orientation_xyzw");
    if (position && orientation && position->kind_case() == Value::kListValue &&
        orientation->kind_case() == Value::kListValue &&
        position->list_value().values_size() == 3 && orientation->list_value().values_size() == 4) {
      Struct pose;
      set(&pose, "port", "end_effector_pose");
      auto* fields = (*pose.mutable_fields())["payload"].mutable_struct_value()->mutable_fields();
      *(*fields)["sample"].mutable_struct_value() = *sample;
      (*fields)["position_m"] = *position;
      (*fields)["orientation_xyzw"] = *orientation;
      return emit_output(node, pose, node->max_output_bytes);
    }
  }
  return 0;
}
}  // namespace

int32_t CameraFrame::publish(isos_node_handle* node) const {
  const auto emitted = node->emit(node->host_context,
                                  reinterpret_cast<const std::uint8_t*>(json.data()), json.size());
  if (emitted != 0) return emitted;
  ++node->frame_sequence;
  if (quality > 0 && quality < node->jpeg_quality && node->log) {
    const auto now = std::chrono::steady_clock::now();
    if (now >= node->next_jpeg_warning) {
      constexpr std::uint32_t warning_level = 3;
      char message[192];
      const int length = std::snprintf(
          message, sizeof(message),
          "jpeg_quality_reduced: frame sequence %llu, requested quality %d, delivered quality "
          "%d, payload budget %zu bytes",
          static_cast<unsigned long long>(node->frame_sequence), node->jpeg_quality, quality,
          node->max_output_bytes);
      if (length > 0 && static_cast<std::size_t>(length) < sizeof(message)) {
        node->next_jpeg_warning = now + std::chrono::seconds(30);
        node->log(node->host_context, warning_level, reinterpret_cast<const std::uint8_t*>(message),
                  length);
      }
    }
  }
  return 0;
}

int32_t observe_impl(isos_node_handle* node, CameraFrame* pending, std::stop_token stop) {
  if (!node) return -1;
  std::lock_guard lock(node->mutex);
  if (!node->started || node->stopped || node->camera_control_only) return -1;
  // Protobuf Struct numbers must preserve the stream counter exactly as JSON integers.
  if (node->kind == DeviceKind::Camera && node->frame_sequence >= 9007199254740991ULL) return -1;
  return node->service_instance == "robocasa" ? observe_robocasa(node, pending, stop)
                                              : observe_native(node);
}
}  // namespace mujoco::node
