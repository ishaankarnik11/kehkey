// Keeps the Wi-Fi station connected and logs why when it is not.
#pragma once

#include <Arduino.h>

class WifiLink {
 public:
  WifiLink(const char *ssid, const char *password, uint32_t retryMs)
      : ssid_(ssid), password_(password), retryMs_(retryMs) {}

  void begin();
  // Call often. Returns true once each time the connection comes up.
  bool poll();
  bool connected() const;

 private:
  void connect();

  const char *const ssid_;
  const char *const password_;
  const uint32_t retryMs_;
  bool started_ = false;
  bool wasConnected_ = false;
  uint32_t attemptAt_ = 0;
};
