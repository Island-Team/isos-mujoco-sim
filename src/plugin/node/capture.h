#pragma once

#include <condition_variable>
#include <thread>

#include "binding.h"

namespace mujoco::node {
// A completed observation owns its encoded envelope. Only the host thread may
// publish it, commit its sequence or report a quality reduction.
struct CameraFrame {
  std::string json;
  int quality = 0;
  int32_t publish(isos_node_handle* node) const;
};

class CameraCapture {
 public:
  explicit CameraCapture(isos_node_handle* node);
  int32_t poll();
  void stop();

 private:
  void run(std::stop_token stop);
  enum class State { Idle, Pending, Ready, Failed, Stopped };
  isos_node_handle* node_;
  std::mutex mutex_;
  std::condition_variable_any wake_;
  State state_ = State::Idle;
  CameraFrame frame_;
  // Destroy first so even a direct destroy joins before freeing the slot.
  std::jthread worker_;
};
}  // namespace mujoco::node
