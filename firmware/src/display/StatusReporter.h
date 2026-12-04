// Gathers the device's state from the other modules and puts it, or the open
// menu, on the screen.
#pragma once

#include "ble/HostManager.h"
#include "display/StatusScreen.h"
#include "menu/Menu.h"
#include "modes/StreamMode.h"
#include "net/WifiLink.h"
#include "output/BleKeyboardOutput.h"
#include "output/TypingQueue.h"
#include "stt/CostMeter.h"
#include "stt/ServiceList.h"
#include "stt/SttClient.h"
#include "stt/SttStream.h"

class StatusReporter {
 public:
  StatusReporter(StatusScreen &screen, const WifiLink &wifi, const BleKeyboardOutput &keyboard,
                 const SttClient &client, const SttStream &stream, const StreamMode &mode,
                 const TypingQueue &typing, const CostMeter &costs, const Menu &menu,
                 const HostManager &hosts, const ServiceList &services, const char *wifiName,
                 const char *bluetoothName)
      : screen_(screen),
        wifi_(wifi),
        keyboard_(keyboard),
        client_(client),
        stream_(stream),
        mode_(mode),
        typing_(typing),
        costs_(costs),
        menu_(menu),
        hosts_(hosts),
        services_(services),
        wifiName_(wifiName),
        bluetoothName_(bluetoothName) {}

  void update();
  // While the server's list of services is being fetched.
  void setLoadingServices(bool loading) { loadingServices_ = loading; }

 private:
  // A title, the menu's selectable lines and a hint.
  void showLines(const char *title, const char *hint);
  void showPairing();
  void showNotice();
  String deviceName(uint8_t slot) const;
  String cleanupInUse() const;
  DeviceStatus status() const;
  String serverName() const;
  const char *headline(bool serverKnown) const;

  StatusScreen &screen_;
  const WifiLink &wifi_;
  const BleKeyboardOutput &keyboard_;
  const SttClient &client_;
  const SttStream &stream_;
  const StreamMode &mode_;
  const TypingQueue &typing_;
  const CostMeter &costs_;
  const Menu &menu_;
  const HostManager &hosts_;
  const ServiceList &services_;
  bool loadingServices_ = false;
  const char *const wifiName_;
  const char *const bluetoothName_;
};
