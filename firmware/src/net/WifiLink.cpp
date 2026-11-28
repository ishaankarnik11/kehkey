#include "net/WifiLink.h"

#include <WiFi.h>

#include "diag/Log.h"

namespace {

const char *hintFor(uint8_t reason) {
  switch (reason) {
    case WIFI_REASON_NO_AP_FOUND:
      return "network not found. Check the name. iPhone: keep the Personal Hotspot "
             "screen open and turn Maximize Compatibility on";
    case WIFI_REASON_AUTH_EXPIRE:
    case WIFI_REASON_AUTH_FAIL:
    case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_HANDSHAKE_TIMEOUT:
      return "check the password";
    default:
      return "will retry";
  }
}

void onDisconnected(arduino_event_id_t, arduino_event_info_t info) {
  const uint8_t reason = info.wifi_sta_disconnected.reason;
  if (reason == WIFI_REASON_ASSOC_LEAVE) return;  // we disconnected on purpose
  LOGF("wifi", "disconnected, reason %u: %s", reason, hintFor(reason));
}

}  // namespace

void WifiLink::begin() {
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(false);  // poll() retries, so each attempt is logged
  WiFi.onEvent(onDisconnected, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  // Wi-Fi power saving stays on: the ESP32 requires it while Bluetooth is active.
  started_ = true;
  connect();
}

void WifiLink::connect() {
  LOGF("wifi", "connecting to \"%s\"", ssid_);
  attemptAt_ = millis();
  WiFi.begin(ssid_, password_);
}

bool WifiLink::connected() const { return started_ && WiFi.status() == WL_CONNECTED; }

bool WifiLink::poll() {
  if (!started_) return false;
  const bool up = connected();
  const bool cameUp = up && !wasConnected_;

  if (cameUp) {
    LOGF("wifi", "connected: IP %s, gateway %s, channel %d, signal %d dBm",
         WiFi.localIP().toString().c_str(), WiFi.gatewayIP().toString().c_str(),
         static_cast<int>(WiFi.channel()), static_cast<int>(WiFi.RSSI()));
  } else if (!up && wasConnected_) {
    LOGF("wifi", "connection lost");
    attemptAt_ = millis();
  } else if (!up && millis() - attemptAt_ >= retryMs_) {
    WiFi.disconnect();
    connect();
  }
  wasConnected_ = up;
  return cameUp;
}
