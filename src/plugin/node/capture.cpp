#include "capture.h"

namespace mujoco::node {
CameraCapture::CameraCapture(isos_node_handle* node)
    : node_(node), worker_([this](std::stop_token stop) { run(stop); }) {}

void CameraCapture::run(std::stop_token stop) {
  std::unique_lock lock(mutex_);
  while (wake_.wait(lock, stop, [&] { return state_ == State::Pending; })) {
    if (stop.stop_requested()) return;
    lock.unlock();
    CameraFrame next;
    bool ok = false;
    try {
      ok = observe_impl(node_, &next, stop) == 0 && !next.json.empty();
    } catch (...) {
      // Exceptions must be reported through observe, never across the worker boundary.
    }
    lock.lock();
    if (state_ == State::Stopped) return;
    frame_ = std::move(next);
    state_ = ok ? State::Ready : State::Failed;
  }
}

int32_t CameraCapture::poll() {
  std::lock_guard lock(mutex_);
  if (state_ == State::Stopped) return -1;
  if (state_ == State::Pending) return 0;
  if (state_ == State::Failed) {
    state_ = State::Idle;
    return -1;
  }
  if (state_ == State::Ready) {
    state_ = State::Idle;
    CameraFrame ready = std::move(frame_);
    const auto result = ready.publish(node_);
    if (result != 0) return result;
  }
  state_ = State::Pending;
  wake_.notify_one();
  return 0;
}

void CameraCapture::stop() {
  {
    std::lock_guard lock(mutex_);
    state_ = State::Stopped;
    frame_ = {};
  }
  worker_.request_stop();
  if (worker_.joinable()) worker_.join();
}
}  // namespace mujoco::node
