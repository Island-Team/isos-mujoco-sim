#include <google/protobuf/util/json_util.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include <array>
#include <cerrno>
#include <cstring>

#include "binding.h"

namespace mujoco::node {
const Value* field(const Struct& object, const char* name) {
  auto it = object.fields().find(name);
  return it == object.fields().end() ? nullptr : &it->second;
}
std::string string_field(const Struct& object, const char* name) {
  auto* value = field(object, name);
  return value && value->kind_case() == Value::kStringValue ? value->string_value() : "";
}
const Struct* object_field(const Struct& object, const char* name) {
  auto* value = field(object, name);
  return value && value->kind_case() == Value::kStructValue ? &value->struct_value() : nullptr;
}
void set(Struct* object, const char* name, const std::string& value) {
  (*object->mutable_fields())[name].set_string_value(value);
}
void set(Struct* object, const char* name, double value) {
  (*object->mutable_fields())[name].set_number_value(value);
}
bool parse(const std::uint8_t* bytes, std::size_t length, Struct* result) {
  if (!bytes || length == 0 || length > 65536) return false;
  auto status = google::protobuf::util::JsonStringToMessage(
      std::string(reinterpret_cast<const char*>(bytes), length), result);
  return status.ok();
}

int32_t emit_output(isos_node_handle* node, const Struct& output, std::size_t limit) {
  std::string json;
  if (!google::protobuf::util::MessageToJsonString(output, &json).ok() || json.size() > limit)
    return -1;
  return node->emit(node->host_context, reinterpret_cast<const std::uint8_t*>(json.data()),
                    json.size());
}

namespace {
using Clock = std::chrono::steady_clock;
constexpr int io_timeout_ms = 1000;
int wait_ms(Clock::time_point deadline) {
  if (deadline == Clock::time_point::max()) return io_timeout_ms;
  auto remaining = std::chrono::ceil<std::chrono::milliseconds>(deadline - Clock::now());
  return remaining.count() > 0 ? static_cast<int>(remaining.count()) : 0;
}
bool read_exact(int fd, void* data, std::size_t length, Clock::time_point deadline) {
  auto* cursor = static_cast<unsigned char*>(data);
  while (length) {
    pollfd event{fd, POLLIN, 0};
    const int timeout = wait_ms(deadline);
    if (timeout == 0 || ::poll(&event, 1, timeout) <= 0) return false;
    const auto count = ::recv(fd, cursor, length, MSG_DONTWAIT);
    if (count <= 0) return false;
    cursor += count;
    length -= static_cast<std::size_t>(count);
  }
  return true;
}
bool write_exact(int fd, const void* data, std::size_t length, Clock::time_point deadline) {
  auto* cursor = static_cast<const unsigned char*>(data);
  while (length) {
    pollfd event{fd, POLLOUT, 0};
    const int timeout = wait_ms(deadline);
    if (timeout == 0 || ::poll(&event, 1, timeout) <= 0) return false;
    const auto count = ::send(fd, cursor, length, MSG_NOSIGNAL | MSG_DONTWAIT);
    if (count <= 0) return false;
    cursor += count;
    length -= static_cast<std::size_t>(count);
  }
  return true;
}
std::uint32_t decode(const std::array<unsigned char, 8>& header, int offset) {
  return std::uint32_t(header[offset]) | (std::uint32_t(header[offset + 1]) << 8) |
         (std::uint32_t(header[offset + 2]) << 16) | (std::uint32_t(header[offset + 3]) << 24);
}
void encode(std::array<unsigned char, 8>* header, std::uint32_t size) {
  for (int i = 0; i < 4; ++i) (*header)[i] = static_cast<unsigned char>(size >> (i * 8));
}
}  // namespace

bool exchange(isos_node_handle* node, const char* op, Struct* response,
              std::vector<unsigned char>* payload, const Struct* extra, bool allow_rejection,
              std::string_view endpoint, std::stop_token stop) {
  if (endpoint.empty()) endpoint = node->socket;
  if (endpoint.empty() || endpoint.size() >= sizeof(sockaddr_un::sun_path)) return false;
  Struct request;
  set(&request, "version", "2.0.0");
  set(&request, "id", "plugin-" + std::to_string(++node->request));
  set(&request, "node", node->device);
  set(&request, "op", op);
  if (extra) {
    for (const auto& [key, value] : extra->fields()) {
      if (key != "version" && key != "id" && key != "node" && key != "op")
        (*request.mutable_fields())[key] = value;
    }
  }
  std::string json;
  if (!google::protobuf::util::MessageToJsonString(request, &json).ok() || json.size() > 65536)
    return false;
  int fd = ::socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
  if (fd < 0) return false;
  struct Connection {
    int fd;
    ~Connection() { ::close(fd); }
  } connection{fd};
  // Unregister before close so cancellation cannot touch a reused descriptor.
  std::stop_callback cancel(stop, [fd] { ::shutdown(fd, SHUT_RDWR); });
  if (stop.stop_requested()) return false;
  const auto deadline = stop.stop_possible()
                            ? Clock::now() + std::chrono::milliseconds(io_timeout_ms)
                            : Clock::time_point::max();
  sockaddr_un address{};
  address.sun_family = AF_UNIX;
  std::memcpy(address.sun_path, endpoint.data(), endpoint.size());
  if (::connect(fd, reinterpret_cast<sockaddr*>(&address), sizeof(address)) != 0) {
    if (errno != EINPROGRESS) {
      return false;
    }
    pollfd event{fd, POLLOUT, 0};
    int error = 0;
    socklen_t size = sizeof(error);
    const int timeout = wait_ms(deadline);
    if (timeout == 0 || ::poll(&event, 1, timeout) <= 0 ||
        ::getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &size) != 0 || error) {
      return false;
    }
  }
  std::array<unsigned char, 8> header{};
  encode(&header, static_cast<std::uint32_t>(json.size()));
  bool ok = write_exact(fd, header.data(), header.size(), deadline) &&
            write_exact(fd, json.data(), json.size(), deadline) &&
            read_exact(fd, header.data(), header.size(), deadline);
  if (!ok) {
    return false;
  }
  const auto meta_size = decode(header, 0);
  const auto payload_size = decode(header, 4);
  if (meta_size == 0 || meta_size > 65536 || payload_size > 12582912) {
    return false;
  }
  std::string metadata(meta_size, '\0');
  payload->resize(payload_size);
  ok = read_exact(fd, metadata.data(), metadata.size(), deadline) &&
       (payload->empty() || read_exact(fd, payload->data(), payload->size(), deadline));
  if (!ok || !google::protobuf::util::JsonStringToMessage(metadata, response).ok()) return false;
  auto* success = field(*response, "ok");
  return success && success->kind_case() == Value::kBoolValue &&
         (success->bool_value() || allow_rejection) &&
         string_field(*response, "id") == string_field(request, "id");
}
}  // namespace mujoco::node
