// A Bluetooth LE HID keyboard (US layout) built on NimBLE.
#pragma once

#include <NimBLEDevice.h>
#include <NimBLEHIDDevice.h>

#include <atomic>

#include "output/TextOutput.h"

class BleKeyboardOutput : public TextOutput,
                          private NimBLEServerCallbacks,
                          private NimBLECharacteristicCallbacks {
 public:
  BleKeyboardOutput(uint32_t minKeyGapMs, uint32_t maxKeyGapMs, uint32_t pauseAfterSpaceMs)
      : minKeyGapMs_(minKeyGapMs),
        maxKeyGapMs_(maxKeyGapMs),
        pauseAfterSpaceMs_(pauseAfterSpaceMs) {}

  // A device whose connection has just been encrypted.
  struct Peer {
    NimBLEAddress identity;
    bool bonded = false;
  };

  // Sets up the keyboard. Advertising is started separately (HostManager). The
  // object must live as long as the program.
  bool begin(const char *deviceName, const char *manufacturer);

  // Nothing is typed to a device until it has been accepted.
  bool ready() const override { return connected_ && encrypted_ && accepted_ && subscribed_; }
  bool type(const char *text) override;
  // Why typing is or is not possible, for logs.
  const char *status() const;
  bool connected() const { return connected_; }
  bool accepted() const { return accepted_; }
  // Goes up with every disconnection.
  uint32_t disconnects() const { return disconnects_; }
  // True once for each newly encrypted connection.
  bool takeSecured(Peer &peer);
  void accept() {
    hostName_ = "";  // never carry a name over from another device
    accepted_ = true;
  }
  void disconnect();
  // Call from the main loop while idle: asks a newly paired host for its name.
  // Briefly blocks when it does.
  void pollHostName();
  // The host's name, its Bluetooth address if it gives no name, or "".
  const String &hostName() const { return hostName_; }

 private:
  void onConnect(NimBLEServer *server, NimBLEConnInfo &info) override;
  void onDisconnect(NimBLEServer *server, NimBLEConnInfo &info, int reason) override;
  void onAuthenticationComplete(NimBLEConnInfo &info) override;
  void onSubscribe(NimBLECharacteristic *characteristic, NimBLEConnInfo &info,
                   uint16_t subValue) override;
  void onConnParamsUpdate(NimBLEConnInfo &info) override;

  // Sends one keyboard report, retrying while the radio queue is full.
  bool sendReport(uint8_t modifiers, uint8_t usage);
  // Sends a report, then waits so the next one does not crowd it.
  bool sendAndWait(uint8_t modifiers, uint8_t usage, uint32_t gapMs);
  uint32_t keyGapMs() const;
  void noteInterval(uint16_t interval);

  const uint32_t minKeyGapMs_;
  const uint32_t maxKeyGapMs_;
  const uint32_t pauseAfterSpaceMs_;
  NimBLEServer *server_ = nullptr;
  NimBLEHIDDevice *hid_ = nullptr;
  NimBLECharacteristic *input_ = nullptr;
  // Written by the Bluetooth task, read by the main loop.
  std::atomic<bool> connected_{false};
  std::atomic<bool> encrypted_{false};
  std::atomic<bool> subscribed_{false};
  std::atomic<uint16_t> interval_{0};  // connection interval in 1.25 ms units
  std::atomic<uint32_t> pairings_{0};  // counts encrypted connections
  std::atomic<uint32_t> disconnects_{0};
  Peer peer_;                          // written before peerPending_ is set
  std::atomic<bool> peerPending_{false};

  // Set by the main loop.
  std::atomic<bool> accepted_{false};

  // Used only by the main loop.
  String hostName_;
  uint32_t namedPairing_ = 0;
  uint32_t nameTryAt_ = 0;
  uint8_t nameTries_ = 0;
};
