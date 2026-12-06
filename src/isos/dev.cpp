#include "dev.h"

#include <google/protobuf/util/json_util.h>
#include <sys/socket.h>
#include <unistd.h>

#include <boost/asio/buffer.hpp>
#include <boost/asio/io_context.hpp>
#include <boost/asio/ip/tcp.hpp>
#include <boost/beast/core.hpp>
#include <boost/beast/http.hpp>
#include <boost/beast/websocket.hpp>
#include <chrono>
#include <fstream>
#include <future>
#include <iostream>
#include <list>
#include <memory>
#include <thread>
#include <utility>

#include "../mujoco/control.h"
#include "../mujoco/gui.h"

namespace eos_mujoco {
namespace {
namespace asio = boost::asio;
namespace beast = boost::beast;
namespace http = beast::http;
namespace websocket = beast::websocket;
using asio::ip::tcp;
using namespace std::chrono_literals;
constexpr std::size_t kRequestLimit = 16384;
constexpr std::size_t kConnectionLimit = 8;

std::string Encode(const google::protobuf::Struct& result) {
  std::string response;
  if (google::protobuf::util::MessageToJsonString(result, &response).ok()) return response;
  return R"({"ok":false,"status":"failed","error":{"code":"internal","message":"cannot encode result"}})";
}

std::string Execute(DevControl& control, const std::string& body) {
  google::protobuf::Struct request;
  if (!google::protobuf::util::JsonStringToMessage(body, &request).ok())
    return R"({"ok":false,"status":"failed","error":{"code":"invalid_json","message":"expected a JSON object"}})";
  return Encode(control.Execute(request));
}

void ServeConnection(tcp::socket socket, DevControl& control) {
  beast::flat_buffer buffer(kRequestLimit + 8192);
  http::request_parser<http::string_body> parser;
  parser.header_limit(8192);
  parser.body_limit(kRequestLimit);
  boost::system::error_code error;
  http::read(socket, buffer, parser, error);
  if (error) return;
  const auto request = parser.release();
  const auto host = request[http::field::host];
  const bool local_host = host == "127.0.0.1" || host.starts_with("127.0.0.1:") ||
                          host == "localhost" || host.starts_with("localhost:");
  const auto origin = request[http::field::origin];
  const std::string same_origin = "http://" + std::string(host);
  const bool local = local_host && (origin.empty() || origin == same_origin);
  if (local && request.target() == "/v1/ws" && websocket::is_upgrade(request)) {
    if (buffer.size() != 0) return;
    websocket::stream<tcp::socket> stream(std::move(socket));
    stream.read_message_max(kRequestLimit);
    stream.accept(request, error);
    while (!error) {
      stream.read(buffer, error);
      if (error || !stream.got_text()) break;
      const auto result = Execute(control, beast::buffers_to_string(buffer.data()));
      buffer.consume(buffer.size());
      stream.text(true);
      stream.write(asio::buffer(result), error);
    }
    return;
  }
  http::response<http::string_body> reply(http::status::not_found, request.version());
  reply.set(http::field::content_type, "application/json");
  reply.keep_alive(false);
  if (!local) {
    reply.result(http::status::forbidden);
    reply.body() = R"({"error":{"code":"local_access_required","message":"use a loopback URL"}})";
  } else if (request.method() == http::verb::get && request.target() == "/health") {
    reply.result(http::status::ok);
    reply.body() = R"({"status":"ok"})";
  } else if (request.method() == http::verb::get &&
             request.target().starts_with("/v1/observation/")) {
    const auto device = request.target().substr(std::string_view("/v1/observation/").size());
    const auto result = control.Observe({device.data(), device.size()});
    reply.result(result.fields().contains("payload") ? http::status::ok : http::status::not_found);
    reply.body() = Encode(result);
  } else if (request.method() == http::verb::post && request.target() == "/v1/command") {
    if (request[http::field::content_type] != "application/json") {
      reply.result(http::status::unsupported_media_type);
      reply.body() =
          R"({"error":{"code":"invalid_media_type","message":"expected application/json"}})";
    } else {
      reply.result(http::status::ok);
      reply.body() = Execute(control, request.body());
    }
  } else {
    reply.body() = R"({"error":{"code":"not_found","message":"unknown endpoint"}})";
  }
  reply.prepare_payload();
  http::write(socket, reply, error);
}

struct Connection {
  explicit Connection(int descriptor) : descriptor(descriptor) {}
  ~Connection() {
    ::shutdown(descriptor, SHUT_RDWR);
    if (worker.valid()) worker.wait();
    ::close(descriptor);
  }
  int descriptor;
  std::future<void> worker;
};
}  // namespace

void ServeDev(const std::filesystem::path& scene, std::uint16_t port,
              const std::filesystem::path& endpoint_file, const std::atomic_bool& stop,
              bool manual_step, bool gui) {
  SimEngine engine(scene.string());
  std::string error;
  if (!engine.Load(&error) || !engine.Reset(0, &error)) throw std::runtime_error(error);
  DevControl control(engine);
  std::unique_ptr<GuiWindow> window;
  if (gui) window = std::make_unique<GuiWindow>(engine);
  asio::io_context io;
  tcp::acceptor listener(io, {asio::ip::address_v4::loopback(), port});
  listener.non_blocking(true);
  const auto selected_port = listener.local_endpoint().port();
  if (!endpoint_file.empty()) {
    std::ofstream output(endpoint_file);
    if (!(output << selected_port << '\n') || !(output.flush()))
      throw std::runtime_error("cannot publish dev port");
  }
  std::cout << "mujoco_dev_ready http://127.0.0.1:" << selected_port << std::endl;
  std::atomic_bool paused{manual_step};
  std::mutex clock_mutex;
  std::jthread ticker([&](std::stop_token shutdown) {
    engine.RunClock(shutdown, stop, paused, clock_mutex);
  });
  std::list<Connection> connections;
  while (!stop.load()) {
    connections.remove_if([](const auto& connection) {
      return connection.worker.wait_for(0s) == std::future_status::ready;
    });
    if (connections.size() < kConnectionLimit) {
      boost::system::error_code accept_error;
      auto socket = listener.accept(accept_error);
      if (!accept_error) {
        const int descriptor = ::dup(socket.native_handle());
        if (descriptor < 0) continue;
        connections.emplace_back(descriptor);
        connections.back().worker =
            std::async(std::launch::async, [socket = std::move(socket), &control]() mutable {
              ServeConnection(std::move(socket), control);
            });
        continue;
      }
      if (accept_error != asio::error::would_block && accept_error != asio::error::try_again)
        throw boost::system::system_error(accept_error);
    }
    std::this_thread::sleep_for(10ms);
  }
  engine.Execute({Command::Type::Halt});
}
}  // namespace eos_mujoco
