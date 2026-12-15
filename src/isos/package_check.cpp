#include <iostream>
#include <optional>
#include <string>
#include <string_view>

#include "isos_package_check.hpp"

namespace {
namespace check = isos::package_check;

bool selected(const check::Request& request, std::string_view service) {
  return std::ranges::find(request.services, service) != request.services.end();
}

bool read_string(const check::Request& request, std::string_view path, std::string& value) {
  auto bytes = request.at(path);
  return !bytes || (check::detail::JsonReader(*bytes).read(value) &&
                    value.find_first_of(std::string_view("\0\r\n", 3)) == std::string::npos);
}

std::optional<check::Reply> check_path(const check::Request& request, std::string_view pointer,
                                       std::string_view label, bool required, std::string& value) {
  if (read_string(request, pointer, value) &&
      (value.empty() ? !required : value.starts_with('/'))) {
    return std::nullopt;
  }
  // The SDK resolves any reported pointer against the submitted snapshot.
  auto path = request.at(pointer) ? std::optional(std::string(pointer)) : std::nullopt;
  return check::Reply{check::Status::Error, std::string(label) + " requires an absolute path",
                      std::move(path)};
}

check::Reply validate(const check::Request& request) {
  if (request.package.id != "island/mujoco-sim") {
    return {check::Status::Error, "Checker requires the MuJoCo package identity"};
  }
  for (const auto& service : request.services) {
    if (service != "native" && service != "robocasa") {
      return {check::Status::Error, "Selected MuJoCo service is unknown"};
    }
  }

  const bool draft = request.scope == check::Scope::Draft;
  const bool native = selected(request, "native");
  const bool robocasa = selected(request, "robocasa");
  if (draft || native) {
    std::string root;
    if (auto error =
            check_path(request, "/host/mujoco_root", "MuJoCo installation", native, root)) {
      return *error;
    }
  }
  if (draft || robocasa) {
    std::string assets;
    std::string python;
    if (auto error =
            check_path(request, "/host/robocasa_assets", "RoboCasa assets", robocasa, assets)) {
      return *error;
    }
    if (auto error =
            check_path(request, "/host/python_interpreter", "RoboCasa Python", robocasa, python)) {
      return *error;
    }
    if (!assets.empty() && assets == python) {
      return {check::Status::Error, "RoboCasa Python and assets must use distinct paths",
              "/host/python_interpreter"};
    }
  }
  return {check::Status::Ok, "MuJoCo configuration accepted"};
}
}  // namespace

int main() { return check::serve_stdio(validate); }
