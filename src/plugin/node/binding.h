#pragma once

#include <google/protobuf/struct.pb.h>

#include <chrono>
#include <cstdint>
#include <memory>
#include <mutex>
#include <stop_token>
#include <string>
#include <string_view>
#include <vector>

#include "isos_node_v1.h"
#include "isos_node_v2.h"

namespace mujoco::node {
struct CameraFrame;
class CameraCapture;
enum class DeviceKind { Camera, Base, Manipulator, Gripper, Torso, Unknown };
}  // namespace mujoco::node

struct isos_node_handle {
  void* host_context = nullptr;
  int32_t (*emit)(void*, const std::uint8_t*, std::size_t) = nullptr;
  void (*log)(void*, std::uint32_t, const std::uint8_t*, std::size_t) = nullptr;
  std::mutex mutex;
  std::string socket;
  std::string device;
  mujoco::node::DeviceKind kind = mujoco::node::DeviceKind::Unknown;
  std::string run_id;
  std::string revision;
  std::string generation_id;
  std::string service_instance;
  std::string manifest_digest;
  int jpeg_quality = 80;
  bool rgb_frame = false;
  bool camera_control_only = false;
  std::size_t max_output_bytes = 20 * 1024 * 1024;
  bool legacy_contract = false;
  google::protobuf::Struct profile;
  bool started = false;
  bool stopped = false;
  std::uint64_t request = 0;
  std::uint64_t frame_sequence = 0;
  std::chrono::steady_clock::time_point next_jpeg_warning =
      std::chrono::steady_clock::time_point::min();
};

namespace mujoco::node {
using google::protobuf::Struct;
using google::protobuf::Value;

const Value* field(const Struct& object, const char* name);
std::string string_field(const Struct& object, const char* name);
const Struct* object_field(const Struct& object, const char* name);
void set(Struct* object, const char* name, const std::string& value);
void set(Struct* object, const char* name, double value);
bool parse(const std::uint8_t* bytes, std::size_t length, Struct* result);
bool exchange(isos_node_handle* node, const char* op, Struct* response,
              std::vector<unsigned char>* payload, const Struct* extra = nullptr,
              bool allow_rejection = false, std::string_view endpoint = {},
              std::stop_token stop = {});

std::unique_ptr<isos_node_handle> bind(const std::uint8_t* config, std::size_t length);
int32_t emit_output(isos_node_handle* node, const Struct& output, std::size_t limit);
int32_t start_impl(isos_node_handle* node);
int32_t health_impl(isos_node_handle* node);
int32_t observe_impl(isos_node_handle* node, CameraFrame* pending = nullptr,
                     std::stop_token stop = {});
int32_t command_impl(isos_node_handle* node, const std::uint8_t* bytes, std::size_t length);
int32_t stop_impl(isos_node_handle* node);
int32_t stop_managed(isos_node_handle* node, const std::uint8_t* bytes, std::size_t length,
                     const isos_node_host_v2& host, CameraCapture* capture);
}  // namespace mujoco::node
