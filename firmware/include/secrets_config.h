// Loads secrets.h. Without it the example values are used, so the project still
// builds, and the firmware reports at start-up that it is not configured.
#pragma once

#include <string.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

namespace config {

// True once the placeholder values have been replaced.
inline bool secretsFilledIn() {
  return strcmp(WIFI_SSID, "your-network-name") != 0 && strcmp(SERVER_TOKEN, "change-me") != 0;
}

}  // namespace config
