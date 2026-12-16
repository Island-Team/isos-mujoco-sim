#include <memory>

#include "node/binding.h"
#include "node/capture.h"

namespace {
using namespace mujoco::node;

int32_t create(const std::uint8_t* config, std::size_t length, const isos_node_host_v1* host,
               isos_node_handle** out) noexcept {
  try {
    if (!host || host->abi_version != ISOS_NODE_ABI_VERSION ||
        host->struct_size < sizeof(isos_node_host_v1) || !host->emit || !out)
      return -1;
    auto node = bind(config, length);
    if (!node) return -1;
    node->emit = host->emit;
    node->log = host->log;
    node->host_context = host->context;
    *out = node.release();
    return 0;
  } catch (...) {
    return -1;
  }
}
int32_t start(isos_node_handle* node) noexcept {
  try {
    return start_impl(node);
  } catch (...) {
    return -1;
  }
}
int32_t health(isos_node_handle* node) noexcept {
  try {
    return health_impl(node);
  } catch (...) {
    return -1;
  }
}
int32_t input(isos_node_handle* node, const std::uint8_t* bytes, std::size_t length) noexcept {
  try {
    Struct request;
    if (!parse(bytes, length, &request) || string_field(request, "op") != "observe") return -1;
    return observe_impl(node);
  } catch (...) {
    return -1;
  }
}
int32_t stop(isos_node_handle* node) noexcept {
  try {
    return stop_impl(node);
  } catch (...) {
    return -1;
  }
}
void destroy(isos_node_handle* node) noexcept {
  try {
    delete node;
  } catch (...) {
  }
}
const isos_node_api_v1 api{
    ISOS_NODE_ABI_VERSION, sizeof(isos_node_api_v1), create, start, input, health, stop, destroy};
}  // namespace
extern "C" const isos_node_api_v1* isos_node_v1(void) { return &api; }

struct isos_node_v2_handle {
  const isos_node_host_v2* host = nullptr;
  std::unique_ptr<isos_node_handle> node;
  std::unique_ptr<mujoco::node::CameraCapture> capture;
};

namespace {
using namespace mujoco::node;

int32_t create_v2(const std::uint8_t* config, std::size_t length, const isos_node_host_v2* host,
                  isos_node_v2_handle** out) noexcept {
  try {
    if (!host || host->abi_version != ISOS_NODE_ABI_V2 ||
        host->struct_size < sizeof(isos_node_host_v2) || !host->emit || !host->stop_proof || !out)
      return -1;
    auto handle = std::make_unique<isos_node_v2_handle>();
    handle->host = host;
    handle->node = bind(config, length);
    if (!handle->node) return -1;
    handle->node->emit = host->emit;
    handle->node->log = host->log;
    handle->node->host_context = host->context;
    *out = handle.release();
    return 0;
  } catch (...) {
    return -1;
  }
}
int32_t start_v2(isos_node_v2_handle* handle) noexcept {
  try {
    if (!handle || handle->capture || start_impl(handle->node.get()) != 0) return -1;
    auto* node = handle->node.get();
    if (node->kind == DeviceKind::Camera && !node->camera_control_only &&
        node->service_instance == "robocasa" && !node->legacy_contract) {
      handle->capture = std::make_unique<CameraCapture>(node);
    }
    return 0;
  } catch (...) {
    return -1;
  }
}
int32_t observe_v2(isos_node_v2_handle* handle, const std::uint8_t* bytes,
                   std::size_t length) noexcept {
  try {
    if (!handle || !handle->node) return -1;
    Struct request;
    if (bytes && length && !parse(bytes, length, &request)) return -1;
    return handle->capture ? handle->capture->poll() : observe_impl(handle->node.get());
  } catch (...) {
    return -1;
  }
}

int32_t command_v2(isos_node_v2_handle* handle, const std::uint8_t* bytes,
                   std::size_t length) noexcept {
  try {
    return handle ? command_impl(handle->node.get(), bytes, length) : -1;
  } catch (...) {
    return -1;
  }
}
int32_t health_v2(isos_node_v2_handle* handle) noexcept {
  try {
    return handle ? health_impl(handle->node.get()) : -1;
  } catch (...) {
    return -1;
  }
}

int32_t stop_v2(isos_node_v2_handle* handle, const std::uint8_t* bytes,
                std::size_t length) noexcept {
  try {
    return handle ? stop_managed(handle->node.get(), bytes, length, *handle->host,
                                 handle->capture.get())
                  : -1;
  } catch (...) {
    return -1;
  }
}
void destroy_v2(isos_node_v2_handle* handle) noexcept {
  try {
    delete handle;
  } catch (...) {
  }
}
const isos_node_api_v2 api_v2{ISOS_NODE_ABI_V2, sizeof(isos_node_api_v2),
                              create_v2,        start_v2,
                              observe_v2,       command_v2,
                              health_v2,        stop_v2,
                              destroy_v2};
}  // namespace
extern "C" const isos_node_api_v2* isos_node_v2(void) { return &api_v2; }
