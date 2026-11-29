#include "display/StatusReporter.h"

#include <WiFi.h>

String StatusReporter::serverName() const {
  if (stream_.unreachable()) return "";
  return stream_.serverName().length() ? stream_.serverName() : client_.serverName();
}

// The most urgent thing to know, in at most 8 characters.
const char *StatusReporter::headline(bool serverKnown) const {
  switch (mode_.activity()) {
    case StreamMode::Activity::Listening:
      return "LISTEN";
    case StreamMode::Activity::Finishing:
      return "WAIT";
    case StreamMode::Activity::Idle:
      break;
  }
  if (typing_.busy()) return "TYPING";
  if (!wifi_.connected()) return "NO WIFI";
  if (!keyboard_.ready()) return "NO HOST";
  if (!serverKnown) return "NOSERVER";
  return "READY";
}

void StatusReporter::update() {
  DeviceStatus status;
  const String server = serverName();
  status.headline = headline(server.length() > 0);
  status.wifiName = wifiName_;
  status.ipAddress = wifi_.connected() ? WiFi.localIP().toString() : String("not connected");
  status.bluetoothName = bluetoothName_;
  if (!keyboard_.connected()) {
    status.hostName = "none";
  } else {
    status.hostName = keyboard_.hostName().length() ? keyboard_.hostName() : String("...");
  }
  status.serverName = server.length() ? server : String("not found");
  if (typing_.failed()) {
    status.message = "typing failed";
  } else if (mode_.problem()[0] != '\0') {
    status.message = mode_.problem();
  } else if (mode_.activity() == StreamMode::Activity::Idle) {
    status.message = "hold to talk";
  }
  screen_.show(status);
}
