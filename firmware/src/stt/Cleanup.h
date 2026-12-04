// How much the server cleans up dictated text, as chosen on this device. Plain
// C++. The numbers are the menu's lines and what is saved.
#pragma once

#include <stdint.h>
#include <string.h>

namespace cleanup {

constexpr uint8_t kServerDefault = 0;  // nothing chosen yet
constexpr uint8_t kOff = 1;
constexpr uint8_t kLight = 2;
constexpr uint8_t kSmart = 3;

// The server's name for a level, or "" to leave it to the server.
inline const char *id(uint8_t level) {
  switch (level) {
    case kOff:
      return "off";
    case kLight:
      return "light";
    case kSmart:
      return "smart";
    default:
      return "";
  }
}

}  // namespace cleanup
