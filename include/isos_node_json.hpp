#ifndef ISOS_NODE_JSON_HPP
#define ISOS_NODE_JSON_HPP

#include <charconv>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>

namespace isos::eos {

using JsonNumber = std::variant<std::int64_t, std::uint64_t, double>;

template <class T>
struct JsonNullable {
  // A disengaged value encodes an explicit JSON null. Optional fields use a
  // separate outer std::optional to represent an omitted property.
  std::optional<T> value;
};

namespace detail {
class JsonReader;
}  // namespace detail

// Owns one syntactically valid JSON value. A default or moved-from value is null.
class JsonValue {
 public:
  JsonValue() = default;
  JsonValue(const JsonValue&) = default;
  JsonValue& operator=(const JsonValue&) = default;
  JsonValue(JsonValue&& other) noexcept : bytes_(std::move(other.bytes_)) { other.bytes_.clear(); }
  JsonValue& operator=(JsonValue&& other) noexcept {
    if (this != &other) {
      bytes_ = std::move(other.bytes_);
      other.bytes_.clear();
    }
    return *this;
  }

  static std::optional<JsonValue> parse(std::string_view bytes);
  std::string_view json() const { return bytes_.empty() ? std::string_view("null") : bytes_; }
  std::string encode_json() const { return std::string(json()); }

 private:
  friend class detail::JsonReader;
  std::string bytes_;
};

namespace detail {

// Cursor over borrowed bytes. Skipping envelope metadata and locating the raw
// payload do not allocate.
class JsonReader {
 public:
  explicit JsonReader(std::string_view bytes) : bytes_(bytes) {}

  bool take(char token) {
    whitespace();
    return raw(token);
  }

  bool finished() {
    whitespace();
    return position_ == bytes_.size();
  }

  template <class Field>
  bool object(Field field) {
    if (!take('{')) return false;
    if (take('}')) return true;
    do {
      std::string key;
      if (!string(&key) || !take(':') || !field(key)) return false;
    } while (take(','));
    return take('}');
  }

  std::optional<std::string_view> value() {
    whitespace();
    const auto start = position_;
    if (!skip(0)) return std::nullopt;
    return bytes_.substr(start, position_ - start);
  }

  template <bool Integer = false>
  bool read(std::string& out) {
    return string(&out);
  }

  template <bool Integer = false>
  bool read(bool& out) {
    out = peek() == 't';
    return literal(out ? "true" : "false");
  }

  template <bool Integer = false>
  bool read(JsonNumber& out) {
    const auto token = number();
    if (token.empty()) return false;
    const char* end = token.data() + token.size();
    const bool negative = token.front() == '-';
    if (token.find_first_of(".eE") == std::string_view::npos && token != "-0") {
      if (negative) {
        std::int64_t value;
        if (std::from_chars(token.data(), end, value).ec == std::errc{}) {
          out = value;
          return true;
        }
      } else {
        std::uint64_t value;
        if (std::from_chars(token.data(), end, value).ec == std::errc{}) {
          out = value;
          return true;
        }
      }
    }
    double value;
    const auto result = std::from_chars(token.data(), end, value);
    if (result.ec == std::errc::result_out_of_range && magnitude_below_one(token)) {
      value = negative ? -0.0 : 0.0;
    } else if (result.ec != std::errc{} || !std::isfinite(value)) {
      return false;
    }
    if constexpr (Integer) {
      if (std::trunc(value) != value) return false;
    }
    out = value;
    return true;
  }

  template <bool Integer = false, class T>
  bool read(std::vector<T>& out) {
    if (!take('[')) return false;
    if (take(']')) return true;
    do {
      T item{};
      if (!read<Integer>(item)) return false;
      out.push_back(std::move(item));
    } while (take(','));
    return take(']');
  }

  template <bool Integer = false, class T>
  bool read(std::map<std::string, T>& out) {
    std::map<std::string, T> decoded;
    if (!object([&](std::string_view key) {
          auto [entry, inserted] = decoded.try_emplace(std::string(key));
          return inserted && read<Integer>(entry->second);
        })) {
      return false;
    }
    out = std::move(decoded);
    return true;
  }

  template <bool Integer = false>
  bool read(JsonValue& out) {
    const auto raw = value();
    if (!raw) return false;
    out.bytes_.assign(*raw);
    return true;
  }

  template <bool Integer = false, class T>
  bool read(std::optional<T>& out) {
    return read<Integer>(out.emplace());
  }

  template <bool Integer = false, class T>
  bool read(JsonNullable<T>& out) {
    if (literal("null")) {
      out.value.reset();
      return true;
    }
    return read<Integer>(out.value.emplace());
  }

  template <bool Integer = false, class T>
  auto read(T& out) -> decltype(out.decode_record(*this)) {
    return out.decode_record(*this);
  }

 private:
  char current() const { return position_ < bytes_.size() ? bytes_[position_] : '\0'; }

  void whitespace() {
    while (current() == ' ' || current() == '\t' || current() == '\n' || current() == '\r') {
      ++position_;
    }
  }

  char peek() {
    whitespace();
    return current();
  }

  bool raw(char token) {
    if (position_ == bytes_.size() || current() != token) return false;
    ++position_;
    return true;
  }

  bool literal(std::string_view token) {
    whitespace();
    if (bytes_.substr(position_, token.size()) != token) return false;
    position_ += token.size();
    return true;
  }

  static bool digit(char byte) { return byte >= '0' && byte <= '9'; }

  bool digits() {
    const auto start = position_;
    while (digit(current())) ++position_;
    return position_ != start;
  }

  std::string_view number() {
    whitespace();
    const auto start = position_;
    raw('-');
    if (!raw('0') && !digits()) return {};
    if (raw('.') && !digits()) return {};
    if (raw('e') || raw('E')) {
      if (!raw('+')) raw('-');
      if (!digits()) return {};
    }
    return bytes_.substr(start, position_ - start);
  }

  // Called only for a syntactically valid number outside the binary64 range.
  // A magnitude below one means underflow, which JSON deserializers round to 0.
  static bool magnitude_below_one(std::string_view token) {
    if (token.front() == '-') token.remove_prefix(1);
    const auto exponent_at = token.find_first_of("eE");
    const auto mantissa = token.substr(0, exponent_at);
    const auto dot = mantissa.find('.');
    const auto first = mantissa.find_first_not_of("0.");
    if (first == std::string_view::npos) return true;
    const auto whole = dot == std::string_view::npos ? mantissa.size() : dot;
    const auto digit_index = first - (dot < first);
    if (exponent_at == std::string_view::npos) return whole <= digit_index;
    auto exponent = token.substr(exponent_at + 1);
    const bool negative = exponent.front() == '-';
    if (negative || exponent.front() == '+') exponent.remove_prefix(1);
    std::size_t shift = 0;
    const auto result = std::from_chars(exponent.data(), exponent.data() + exponent.size(), shift);
    if (result.ec == std::errc::result_out_of_range) return negative;
    return negative ? (whole <= digit_index || shift >= whole - digit_index)
                    : (whole <= digit_index && shift <= digit_index - whole);
  }

  bool hex4(std::uint32_t& value) {
    value = 0;
    for (int i = 0; i < 4; ++i) {
      const char byte = current();
      if (digit(byte))
        value = value * 16 + (byte - '0');
      else if (byte >= 'a' && byte <= 'f')
        value = value * 16 + (byte - 'a' + 10);
      else if (byte >= 'A' && byte <= 'F')
        value = value * 16 + (byte - 'A' + 10);
      else
        return false;
      ++position_;
    }
    return true;
  }

  static void append_utf8(std::string& out, std::uint32_t code) {
    if (code >= 0x10000) {
      out += static_cast<char>(0xf0 | (code >> 18));
      out += static_cast<char>(0x80 | ((code >> 12) & 0x3f));
    } else if (code >= 0x800) {
      out += static_cast<char>(0xe0 | (code >> 12));
    }
    if (code >= 0x800)
      out += static_cast<char>(0x80 | ((code >> 6) & 0x3f));
    else if (code >= 0x80)
      out += static_cast<char>(0xc0 | (code >> 6));
    out += static_cast<char>(code < 0x80 ? code : 0x80 | (code & 0x3f));
  }

  bool escape(std::string* out) {
    const char byte = current();
    if (!raw(byte)) return false;
    if (byte == 'u') {
      std::uint32_t code;
      if (!hex4(code)) return false;
      if (code >= 0xd800 && code <= 0xdbff) {
        std::uint32_t low;
        if (!raw('\\') || !raw('u') || !hex4(low) || low < 0xdc00 || low > 0xdfff) return false;
        code = 0x10000 + ((code - 0xd800) << 10) + low - 0xdc00;
      } else if (code >= 0xdc00 && code <= 0xdfff) {
        return false;
      }
      if (out) append_utf8(*out, code);
      return true;
    }
    constexpr std::string_view escapes = "\"\\/bfnrt";
    constexpr std::string_view decoded = "\"\\/\b\f\n\r\t";
    const auto index = escapes.find(byte);
    if (index == std::string_view::npos) return false;
    if (out) *out += decoded[index];
    return true;
  }

  bool utf8(unsigned char lead) {
    unsigned char low = 0x80;
    unsigned char high = 0xbf;
    int tail;
    if (lead >= 0xc2 && lead <= 0xdf) {
      tail = 1;
    } else if (lead >= 0xe0 && lead <= 0xef) {
      tail = 2;
      if (lead == 0xe0) low = 0xa0;
      if (lead == 0xed) high = 0x9f;
    } else if (lead >= 0xf0 && lead <= 0xf4) {
      tail = 3;
      if (lead == 0xf0) low = 0x90;
      if (lead == 0xf4) high = 0x8f;
    } else {
      return false;
    }
    while (tail-- > 0) {
      const auto byte = static_cast<unsigned char>(current());
      if (byte < low || byte > high) return false;
      ++position_;
      low = 0x80;
      high = 0xbf;
    }
    return true;
  }

  bool string(std::string* out) {
    if (!take('"')) return false;
    while (position_ < bytes_.size()) {
      const auto start = position_;
      const auto byte = static_cast<unsigned char>(bytes_[position_++]);
      if (byte == '"') return true;
      if (byte == '\\') {
        if (!escape(out)) return false;
      } else {
        if (byte < 0x20 || (byte >= 0x80 && !utf8(byte))) return false;
        if (out) out->append(bytes_.substr(start, position_ - start));
      }
    }
    return false;
  }

  bool skip(unsigned depth) {
    if (depth > 32) return false;
    switch (peek()) {
      case '"':
        return string(nullptr);
      case 't':
        return literal("true");
      case 'f':
        return literal("false");
      case 'n':
        return literal("null");
      case '{':
        take('{');
        if (take('}')) return true;
        do {
          if (!string(nullptr) || !take(':') || !skip(depth + 1)) return false;
        } while (take(','));
        return take('}');
      case '[':
        take('[');
        if (take(']')) return true;
        do {
          if (!skip(depth + 1)) return false;
        } while (take(','));
        return take(']');
      default:
        return !number().empty();
    }
  }

  std::string_view bytes_;
  std::size_t position_ = 0;
};

}  // namespace detail

inline std::optional<JsonValue> JsonValue::parse(std::string_view bytes) {
  detail::JsonReader reader(bytes);
  JsonValue value;
  if (!reader.read(value) || !reader.finished()) return std::nullopt;
  return value;
}

}  // namespace isos::eos

#endif
