#pragma once

#include <atomic>
#include <cstdint>
#include <filesystem>

namespace eos_mujoco {

void ServeDev(const std::filesystem::path& scene, std::uint16_t port,
              const std::filesystem::path& endpoint_file, const std::atomic_bool& stop,
              bool manual_step, bool gui);

}  // namespace eos_mujoco
