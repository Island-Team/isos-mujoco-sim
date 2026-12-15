#ifndef ISOS_PACKAGE_CHECK_HPP
#define ISOS_PACKAGE_CHECK_HPP

#include <algorithm>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>

#include "isos_node_json.hpp"

namespace isos::package_check {

enum class Scope { Draft, Selection };
enum class Status { Ok, Error };

struct Pin {
  std::string id;
  std::string version;
  std::optional<std::string> uuid;
};

struct InputFile {
  std::string path;
  std::string sha256;
};

struct Request {
  std::string protocol;
  Pin package;
  Scope scope = Scope::Draft;
  std::vector<std::string> services;
  std::optional<std::map<std::string, InputFile>> inputs;
  /// The original config JSON stays valid for the duration of the callback.
  std::string_view config;

  /// Locate a JSON value without copying it, using its JSON Pointer.
  std::optional<std::string_view> at(std::string_view pointer) const;
};

struct Reply {
  Status status;
  std::string message;
  std::optional<std::string> path = std::nullopt;
};

namespace detail {

using eos::detail::JsonReader;

inline constexpr std::size_t max_request = 1'048'576;
inline constexpr std::size_t max_reply = 8192;
inline constexpr std::size_t max_inputs = 16;

template <typename Field>
bool unique_object(JsonReader& reader, Field field) {
  std::set<std::string> seen;
  return reader.object(
      [&](const std::string& key) { return seen.insert(key).second && field(key); });
}

inline bool lowercase_hex(char byte) {
  return (byte >= '0' && byte <= '9') || (byte >= 'a' && byte <= 'f');
}

inline bool valid_uuid(std::string_view uuid) {
  if (uuid.size() != 36 || uuid[14] != '4' ||
      std::string_view("89ab").find(uuid[19]) == uuid.npos) {
    return false;
  }
  for (std::size_t i = 0; i < uuid.size(); ++i) {
    if (i == 8 || i == 13 || i == 18 || i == 23) {
      if (uuid[i] != '-') return false;
    } else if (!lowercase_hex(uuid[i])) {
      return false;
    }
  }
  return true;
}

inline bool read_pin(JsonReader& reader, Pin& pin) {
  bool id = false;
  bool version = false;
  return unique_object(reader,
                       [&](const std::string& key) {
                         if (key == "id") return id = reader.read(pin.id);
                         if (key == "version") return version = reader.read(pin.version);
                         if (key == "uuid") {
                           auto& uuid = pin.uuid.emplace();
                           return reader.read(uuid) && valid_uuid(uuid);
                         }
                         return false;
                       }) &&
         id && version;
}

inline bool valid_input_id(std::string_view id) {
  return !id.empty() && id.size() <= 64 && std::all_of(id.begin(), id.end(), [](char byte) {
    return (byte >= 'a' && byte <= 'z') || (byte >= '0' && byte <= '9') || byte == '-' ||
           byte == '_';
  });
}

inline bool read_inputs(JsonReader& reader, std::map<std::string, InputFile>& inputs) {
  return unique_object(reader, [&](const std::string& id) {
    if (inputs.size() == max_inputs || !valid_input_id(id)) return false;
    InputFile file;
    if (!unique_object(reader,
                       [&](const std::string& key) {
                         if (key == "path") return reader.read(file.path);
                         if (key == "sha256") return reader.read(file.sha256);
                         return false;
                       }) ||
        file.path != "/inputs/" + id || file.sha256.size() != 64 ||
        !std::all_of(file.sha256.begin(), file.sha256.end(), lowercase_hex)) {
      return false;
    }
    inputs.emplace(id, std::move(file));
    return true;
  });
}

inline bool read_request(std::string_view bytes, Request& request) {
  JsonReader reader(bytes);
  bool has_package = false;
  bool has_scope = false;
  bool has_services = false;
  if (!unique_object(reader,
                     [&](const std::string& key) {
                       if (key == "protocol") return reader.read(request.protocol);
                       if (key == "package") return has_package = read_pin(reader, request.package);
                       if (key == "scope") {
                         std::string scope;
                         if (!reader.read(scope) || (scope != "draft" && scope != "selection"))
                           return false;
                         request.scope = scope == "draft" ? Scope::Draft : Scope::Selection;
                         return has_scope = true;
                       }
                       if (key == "services") return has_services = reader.read(request.services);
                       if (key == "config") {
                         request.config = reader.value().value_or(std::string_view{});
                         return !request.config.empty() && request.config.front() == '{';
                       }
                       if (key == "inputs") return read_inputs(reader, request.inputs.emplace());
                       return false;
                     }) ||
      !reader.finished() || !has_package || !has_scope || !has_services || request.config.empty() ||
      (request.scope == Scope::Draft && !request.services.empty())) {
    return false;
  }
  if (request.protocol == "isos.package-check@v1") return !request.inputs && !request.package.uuid;
  return request.protocol == "isos.package-check@v2" && request.inputs.has_value();
}

inline std::optional<std::string> pointer_key(std::string_view token) {
  std::string key;
  key.reserve(token.size());
  for (std::size_t i = 0; i < token.size(); ++i) {
    if (token[i] != '~') {
      key += token[i];
    } else if (++i == token.size() || (token[i] != '0' && token[i] != '1')) {
      return std::nullopt;
    } else {
      key += token[i] == '0' ? '~' : '/';
    }
  }
  return key;
}

inline std::optional<std::string_view> child(std::string_view node, const std::string& key) {
  if (node.empty()) return std::nullopt;
  JsonReader reader(node);
  if (node.front() == '{') {
    std::optional<std::string_view> found;
    if (!reader.object([&](const std::string& name) {
          const auto value = reader.value();
          if (name == key) found = value;
          return value.has_value();
        })) {
      return std::nullopt;
    }
    return found;
  }
  if (!reader.take('[') || key.empty() ||
      !std::all_of(key.begin(), key.end(), [](char byte) { return byte >= '0' && byte <= '9'; }) ||
      (key.size() > 1 && key.front() == '0')) {
    return std::nullopt;
  }
  std::size_t wanted;
  if (std::from_chars(key.data(), key.data() + key.size(), wanted).ec != std::errc{}) {
    return std::nullopt;
  }
  for (std::size_t actual = 0;; ++actual) {
    const auto value = reader.value();
    if (!value || actual == wanted) return value;
    if (!reader.take(',')) return std::nullopt;
  }
}

inline void append_json_string(std::string& out, std::string_view string) {
  constexpr std::string_view hex = "0123456789abcdef";
  out += '"';
  for (const unsigned char byte : string) {
    if (byte == '"' || byte == '\\') out += '\\';
    if (byte < 0x20) {
      out += "\\u00";
      out += hex[byte >> 4];
      out += hex[byte & 0xf];
    } else {
      out += static_cast<char>(byte);
    }
  }
  out += '"';
}

inline bool visible_message(std::string_view message) {
  if (message.empty() || message.size() > 2048) return false;
  std::string encoded;
  append_json_string(encoded, message);
  JsonReader utf8(encoded);
  if (!utf8.value() || !utf8.finished()) return false;

  // JsonReader has already validated the UTF-8 sequences.
  bool visible = false;
  while (!message.empty()) {
    const auto lead = static_cast<unsigned char>(message.front());
    const unsigned tail = lead < 0x80 ? 0 : lead < 0xe0 ? 1 : lead < 0xf0 ? 2 : 3;
    std::uint32_t codepoint = tail == 0 ? lead : lead & (0x7f >> (tail + 1));
    for (unsigned i = 1; i <= tail; ++i) {
      codepoint = (codepoint << 6) | (static_cast<unsigned char>(message[i]) & 0x3f);
    }
    message.remove_prefix(tail + 1);
    if (codepoint < 0x20 || (codepoint >= 0x7f && codepoint <= 0x9f)) return false;
    const bool whitespace = codepoint == 0x20 || codepoint == 0xa0 || codepoint == 0x1680 ||
                            (codepoint >= 0x2000 && codepoint <= 0x200a) || codepoint == 0x2028 ||
                            codepoint == 0x2029 || codepoint == 0x202f || codepoint == 0x205f ||
                            codepoint == 0x3000;
    visible |= !whitespace;
  }
  return visible;
}

}  // namespace detail

inline std::optional<std::string_view> Request::at(std::string_view pointer) const {
  if (!pointer.empty() && pointer.front() != '/') return std::nullopt;
  std::optional<std::string_view> value = config;
  while (!pointer.empty() && value) {
    pointer.remove_prefix(1);
    const auto next = pointer.find('/');
    const auto key = detail::pointer_key(pointer.substr(0, next));
    if (!key) return std::nullopt;
    value = detail::child(*value, *key);
    if (next == pointer.npos) break;
    pointer.remove_prefix(next);
  }
  return value;
}

/// Read one bounded request through EOF and invoke the callback once. Both
/// package outcomes exit zero. Invalid exchanges return nonzero and emit no reply.
template <typename Check>
int serve(std::istream& input, std::ostream& output, Check&& check) {
  try {
    std::string bytes;
    char chunk[4096];
    do {
      input.read(chunk, sizeof(chunk));
      bytes.append(chunk, static_cast<std::size_t>(input.gcount()));
      if (bytes.size() > detail::max_request) return 1;
    } while (input);
    Request request;
    if (input.bad() || !input.eof() || !detail::read_request(bytes, request)) return 1;
    const Reply reply = std::forward<Check>(check)(std::as_const(request));
    if ((reply.status != Status::Ok && reply.status != Status::Error) ||
        !detail::visible_message(reply.message) ||
        (reply.path &&
         (reply.path->empty() || reply.path->size() > 1024 || !request.at(*reply.path)))) {
      return 1;
    }

    std::string encoded = reply.status == Status::Ok ? R"({"status":"ok","message":)"
                                                     : R"({"status":"error","message":)";
    detail::append_json_string(encoded, reply.message);
    if (reply.path) {
      encoded += R"(,"path":)";
      detail::append_json_string(encoded, *reply.path);
    }
    encoded += '}';
    if (encoded.size() > detail::max_reply) return 1;
    output << encoded;
    output.flush();
    return output.good() ? 0 : 1;
  } catch (...) {
    return 1;
  }
}

template <typename Check>
int serve_stdio(Check&& check) {
  return serve(std::cin, std::cout, std::forward<Check>(check));
}

}  // namespace isos::package_check

#endif
