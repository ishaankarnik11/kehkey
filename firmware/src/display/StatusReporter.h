// Gathers the device's state from the other modules and puts it on the screen.
#pragma once

#include "display/StatusScreen.h"
#include "modes/StreamMode.h"
#include "net/WifiLink.h"
#include "output/BleKeyboardOutput.h"
#include "output/TypingQueue.h"
#include "stt/SttClient.h"
#include "stt/SttStream.h"

class StatusReporter {
 public:
  StatusReporter(StatusScreen &screen, const WifiLink &wifi, const BleKeyboardOutput &keyboard,
                 const SttClient &client, const SttStream &stream, const StreamMode &mode,
                 const TypingQueue &typing, const char *wifiName, const char *bluetoothName)
      : screen_(screen),
        wifi_(wifi),
        keyboard_(keyboard),
        client_(client),
        stream_(stream),
        mode_(mode),
        typing_(typing),
        wifiName_(wifiName),
        bluetoothName_(bluetoothName) {}

  void update();

 private:
  String serverName() const;
  const char *headline(bool serverKnown) const;

  StatusScreen &screen_;
  const WifiLink &wifi_;
  const BleKeyboardOutput &keyboard_;
  const SttClient &client_;
  const SttStream &stream_;
  const StreamMode &mode_;
  const TypingQueue &typing_;
  const char *const wifiName_;
  const char *const bluetoothName_;
};
