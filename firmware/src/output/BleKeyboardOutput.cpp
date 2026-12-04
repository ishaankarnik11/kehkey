#include "output/BleKeyboardOutput.h"

#include "diag/Log.h"
#include "output/UsKeymap.h"

namespace {

constexpr uint8_t kReportId = 1;
constexpr uint8_t kLeftShift = 0x02;
constexpr int kSendAttempts = 25;

// Connection settings we ask the host for, to type quickly: an interval of
// 11.25 to 15 ms (units of 1.25 ms), no latency, 4 s timeout (units of 10 ms).
// The host may refuse.
constexpr uint16_t kWantedMinInterval = 9;
constexpr uint16_t kWantedMaxInterval = 12;
constexpr uint16_t kWantedTimeout = 400;

// The host's name is the "Device Name" of its Generic Access service. A host
// is busy right after pairing, so wait before asking, and retry a few times.
constexpr uint16_t kGapService = 0x1800;
constexpr uint16_t kDeviceName = 0x2A00;
constexpr uint32_t kNameDelayMs = 2000;
constexpr uint32_t kNameRetryMs = 5000;
constexpr uint8_t kNameAttempts = 3;

// Standard keyboard: modifier byte, reserved byte, six key codes, plus LEDs.
uint8_t kReportMap[] = {
    0x05, 0x01,        // Usage Page (Generic Desktop)
    0x09, 0x06,        // Usage (Keyboard)
    0xA1, 0x01,        // Collection (Application)
    0x85, kReportId,   //   Report ID
    0x05, 0x07,        //   Usage Page (Key Codes)
    0x19, 0xE0,        //   Usage Minimum (Left Control)
    0x29, 0xE7,        //   Usage Maximum (Right GUI)
    0x15, 0x00,        //   Logical Minimum (0)
    0x25, 0x01,        //   Logical Maximum (1)
    0x75, 0x01,        //   Report Size (1)
    0x95, 0x08,        //   Report Count (8)
    0x81, 0x02,        //   Input (Data, Variable): modifiers
    0x95, 0x01,        //   Report Count (1)
    0x75, 0x08,        //   Report Size (8)
    0x81, 0x01,        //   Input (Constant): reserved
    0x95, 0x05,        //   Report Count (5)
    0x75, 0x01,        //   Report Size (1)
    0x05, 0x08,        //   Usage Page (LEDs)
    0x19, 0x01,        //   Usage Minimum (Num Lock)
    0x29, 0x05,        //   Usage Maximum (Kana)
    0x91, 0x02,        //   Output (Data, Variable): LEDs
    0x95, 0x01,        //   Report Count (1)
    0x75, 0x03,        //   Report Size (3)
    0x91, 0x01,        //   Output (Constant): padding
    0x95, 0x06,        //   Report Count (6)
    0x75, 0x08,        //   Report Size (8)
    0x15, 0x00,        //   Logical Minimum (0)
    0x25, 0x65,        //   Logical Maximum (101)
    0x05, 0x07,        //   Usage Page (Key Codes)
    0x19, 0x00,        //   Usage Minimum (0)
    0x29, 0x65,        //   Usage Maximum (101)
    0x81, 0x00,        //   Input (Data, Array): keys
    0xC0,              // End Collection
};

}  // namespace

bool BleKeyboardOutput::begin(const char *deviceName, const char *manufacturer) {
  if (!NimBLEDevice::init(deviceName)) return false;

  // Bond with "Just Works" pairing: the device has no screen or keypad.
  NimBLEDevice::setSecurityAuth(true, false, true);
  NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);

  NimBLEServer *server = NimBLEDevice::createServer();
  if (server == nullptr) return false;
  server_ = server;
  server->setCallbacks(this, false);
  server->advertiseOnDisconnect(false);  // HostManager decides when and as whom

  hid_ = new NimBLEHIDDevice(server);
  hid_->setManufacturer(manufacturer);
  // Placeholder IDs (vendor source: USB), fine for a prototype only.
  hid_->setPnp(0x02, 0x303A, 0x4001, 0x0100);
  hid_->setHidInfo(0x00, 0x02);  // not localised, normally connectable
  hid_->setReportMap(kReportMap, sizeof(kReportMap));
  hid_->setBatteryLevel(100);
  input_ = hid_->getInputReport(kReportId);
  input_->setCallbacks(this);
  hid_->getOutputReport(kReportId);  // hosts expect somewhere to set LEDs

  NimBLEAdvertising *advertising = NimBLEDevice::getAdvertising();
  advertising->setAppearance(HID_KEYBOARD);
  advertising->addServiceUUID(hid_->getHidService()->getUUID());
  advertising->enableScanResponse(true);
  advertising->setName(deviceName);
  return true;
}

bool BleKeyboardOutput::takeSecured(Peer &peer) {
  if (!peerPending_.exchange(false)) return false;
  peer = peer_;
  return true;
}

void BleKeyboardOutput::disconnect() {
  accepted_ = false;
  if (server_ == nullptr) return;
  for (const uint16_t handle : server_->getPeerDevices()) server_->disconnect(handle);
}

const char *BleKeyboardOutput::status() const {
  if (!connected_) return "no host connected";
  if (!encrypted_) return "host connected but not paired";
  if (!accepted_) return "host not accepted";
  if (!subscribed_) return "host has not subscribed to key reports";
  return "ready";
}

bool BleKeyboardOutput::type(const char *text) {
  if (!ready()) {
    LOGF("ble", "cannot type: %s", status());
    return false;
  }

  const uint32_t gap = keyGapMs();
  const uint32_t startedAt = millis();
  uint8_t heldUsage = 0;
  uint8_t heldModifiers = 0;
  unsigned typed = 0;
  unsigned skipped = 0;
  bool ok = true;

  for (const char *c = text; ok && *c != '\0'; ++c) {
    const KeyStroke key = usKeyStroke(*c);
    if (key.usage == 0) {
      ++skipped;
      continue;
    }
    const uint8_t modifiers = key.shift ? kLeftShift : 0;
    // A new key replaces the held one in a single report. A release in between
    // is only needed to repeat the same key or to change Shift.
    if (heldUsage != 0 && (key.usage == heldUsage || modifiers != heldModifiers)) {
      ok = sendAndWait(0, 0, gap);
    }
    ok = ok && sendAndWait(modifiers, key.usage, gap);
    heldUsage = key.usage;
    heldModifiers = modifiers;
    if (ok) ++typed;
    if (ok && (*c == ' ' || *c == '\n') && pauseAfterSpaceMs_ > 0) {
      ok = sendAndWait(0, 0, pauseAfterSpaceMs_);
      heldUsage = 0;
    }
  }

  // Release even after a failure, and twice: a lost release would leave a key
  // repeating on the host.
  const bool released = sendAndWait(0, 0, gap);
  sendAndWait(0, 0, gap);

  if (!ok || !released) {
    LOGF("ble", "typing stopped after %u characters: %s", typed,
         ready() ? "send failed" : status());
    return false;
  }
  LOGF("ble", "sent %u characters in %lu ms (%lu ms per report)", typed,
       static_cast<unsigned long>(millis() - startedAt), static_cast<unsigned long>(gap));
  if (skipped > 0) LOGF("ble", "skipped %u untypeable characters", skipped);
  return true;
}

void BleKeyboardOutput::pollHostName() {
  if (!connected_ || !encrypted_ || !accepted_) {
    hostName_ = "";
    return;
  }
  const uint32_t pairing = pairings_;
  if (pairing != namedPairing_) {  // a new connection
    namedPairing_ = pairing;
    hostName_ = "";
    nameTries_ = 0;
    nameTryAt_ = millis() + kNameDelayMs;
    return;
  }
  if (hostName_.length() > 0 || static_cast<int32_t>(millis() - nameTryAt_) < 0) return;
  if (server_->getConnectedCount() == 0) return;

  const NimBLEConnInfo info = server_->getPeerInfo(static_cast<uint8_t>(0));
  NimBLEClient *client = server_->getClient(info);
  if (client != nullptr) {
    const NimBLEAttValue value =
        client->getValue(NimBLEUUID(kGapService), NimBLEUUID(kDeviceName));
    for (size_t i = 0; i < value.size() && value.data()[i] != 0; ++i) {
      hostName_ += static_cast<char>(value.data()[i]);
    }
  }
  if (hostName_.length() > 0) {
    LOGF("ble", "host name: %s", hostName_.c_str());
    logHeap("host name read");
    return;
  }
  nameTryAt_ = millis() + kNameRetryMs;
  if (++nameTries_ >= kNameAttempts) {
    hostName_ = info.getAddress().toString().c_str();
    hostName_.replace(":", "");  // 12 characters fit the screen
    LOGF("ble", "the host gave no name, showing its address");
  }
}

uint32_t BleKeyboardOutput::keyGapMs() const {
  const uint32_t interval = interval_;
  if (interval == 0) return maxKeyGapMs_;
  const uint32_t intervalMs = (interval * 5 + 3) / 4;  // 1.25 ms units, rounded up
  return constrain(intervalMs, minKeyGapMs_, maxKeyGapMs_);
}

bool BleKeyboardOutput::sendAndWait(uint8_t modifiers, uint8_t usage, uint32_t gapMs) {
  const bool sent = sendReport(modifiers, usage);
  delay(gapMs);
  return sent;
}

void BleKeyboardOutput::noteInterval(uint16_t interval) {
  interval_ = interval;
  const unsigned hundredths = interval * 125U;
  LOGF("ble", "connection interval %u.%02u ms", hundredths / 100, hundredths % 100);
}

bool BleKeyboardOutput::sendReport(uint8_t modifiers, uint8_t usage) {
  const uint8_t report[8] = {modifiers, 0, usage, 0, 0, 0, 0, 0};
  for (int attempt = 0; attempt < kSendAttempts; ++attempt) {
    if (!connected_) return false;
    if (input_->notify(report, sizeof(report))) return true;
    delay(10);
  }
  return false;
}

// A reconnecting host is often encrypted before this is called, so nothing
// about the connection is reset here. onDisconnect() does that.
void BleKeyboardOutput::onConnect(NimBLEServer *, NimBLEConnInfo &info) {
  connected_ = true;
  LOGF("ble", "host connected: %s", info.getAddress().toString().c_str());
  noteInterval(info.getConnInterval());
  logHeap("host connected");
}

void BleKeyboardOutput::onConnParamsUpdate(NimBLEConnInfo &info) {
  noteInterval(info.getConnInterval());
}

void BleKeyboardOutput::onDisconnect(NimBLEServer *, NimBLEConnInfo &, int reason) {
  connected_ = false;
  encrypted_ = false;
  subscribed_ = false;
  accepted_ = false;
  peerPending_ = false;
  interval_ = 0;
  ++disconnects_;
  LOGF("ble", "host disconnected (reason 0x%03x)", reason);
}

void BleKeyboardOutput::onAuthenticationComplete(NimBLEConnInfo &info) {
  encrypted_ = info.isEncrypted();
  if (encrypted_) {
    connected_ = true;
    ++pairings_;
    LOGF("ble", "link encrypted, bonded: %s", info.isBonded() ? "yes" : "no");
    peer_.identity = info.getIdAddress();
    peer_.bonded = info.isBonded();
    peerPending_ = true;
    server_->updateConnParams(info.getConnHandle(), kWantedMinInterval, kWantedMaxInterval, 0,
                              kWantedTimeout);
    logHeap("paired");
  } else {
    LOGF("ble",
         "link not encrypted. If it does not recover by itself, remove the device on the host "
         "and pair again");
  }
}

void BleKeyboardOutput::onSubscribe(NimBLECharacteristic *, NimBLEConnInfo &, uint16_t subValue) {
  subscribed_ = (subValue & 0x0001) != 0;
  LOGF("ble", "host %s key reports", subscribed_ ? "subscribed to" : "unsubscribed from");
}
