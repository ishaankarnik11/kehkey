// Runs Bluetooth connections: advertises the address of the slot in use, lets
// in only that slot's device, handles pairing mode and remembers the saved
// devices in flash. Used from the main loop only.
#pragma once

#include <Arduino.h>
#include <Preferences.h>

#include "ble/HostList.h"
#include "output/BleKeyboardOutput.h"

class HostManager {
 public:
  HostManager(BleKeyboardOutput &keyboard, uint32_t pairingTimeoutMs, uint32_t securityTimeoutMs)
      : keyboard_(keyboard),
        pairingTimeoutMs_(pairingTimeoutMs),
        securityTimeoutMs_(securityTimeoutMs) {}

  // Call once, after the keyboard has started. Starts advertising.
  void begin();
  void poll();

  void switchTo(uint8_t slot);
  // False if every slot is taken.
  bool startPairing();
  void cancelPairing();
  void forget(uint8_t slot);

  const HostList &list() const { return list_; }
  bool pairing() const { return list_.pairing(); }
  // Seconds left in pairing mode, or 0 if it has no time limit.
  uint32_t pairingSecondsLeft() const;
  // True once after pairing mode ended by itself. `paired` says how.
  bool takePairingResult(bool &paired);

 private:
  void decide(const BleKeyboardOutput::Peer &peer);
  // Ends the current connection and advertises afresh.
  void restart();
  void advertise();
  // Keeps advertising while no connection has been reported.
  void keepAdvertising(uint32_t now);
  void deleteUnknownBonds();
  void saveIfChanged();
  void logStoreChanges();
  void logLinkKey(uint16_t handle);

  BleKeyboardOutput &keyboard_;
  const uint32_t pairingTimeoutMs_;
  const uint32_t securityTimeoutMs_;
  Preferences store_;
  HostList list_;
  HostList::Data saved_ = {};
  uint8_t builtIn_[6] = {};
  uint32_t pairingStartedAt_ = 0;
  uint32_t connectedAt_ = 0;
  uint32_t droppedAt_ = 0;
  uint32_t advertisedAt_ = 0;
  uint32_t activeAt_ = 0;  // when advertising was last seen running
  uint32_t linkAt_ = 0;    // since when an unreported link has existed
  uint32_t seenDisconnects_ = 0;
  uint32_t storeCheckedAt_ = 0;
  String lastStore_;
  bool timedPairing_ = false;
  bool wasConnected_ = false;
  bool wasAdvertising_ = false;
  bool hadLink_ = false;
  bool dropping_ = false;       // a disconnect has been asked for
  bool needsRestart_ = true;    // the advertised address may be out of date
  bool resultPending_ = false;
  bool resultPaired_ = false;
};
