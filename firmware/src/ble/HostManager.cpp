#include "ble/HostManager.h"

#include <NimBLEDevice.h>

#include "diag/Log.h"
#include "nimble/nimble/host/include/host/ble_store.h"

namespace {

constexpr char kNamespace[] = "ble-hosts";
constexpr char kKey[] = "list";
constexpr uint32_t kRetryMs = 1000;
// How long advertising must have been off, with no link, to be restarted.
constexpr uint32_t kStoppedMs = 2000;
constexpr uint16_t kHandlesToCheck = 16;
constexpr uint32_t kStoreCheckMs = 250;

// The library reports a connection some time after the link has formed (and
// advertising has stopped). This finds a link at any stage.
bool findLink(uint16_t &handle) {
  ble_gap_conn_desc description;
  for (handle = 0; handle < kHandlesToCheck; ++handle) {
    if (ble_gap_conn_find(handle, &description) == 0) return true;
  }
  return false;
}

// When its storage fills up, the library deletes old records, possibly a saved
// device's pairing, and says nothing. This reports it.
class StoreReporter : public NimBLEDeviceCallbacks {
  int onStoreStatus(struct ble_store_status_event *event, void *arg) override {
    if (event->event_code == BLE_STORE_EVENT_OVERFLOW) {
      LOGF("store", "WARNING: no room for a record of type %d, the library will delete one",
           event->overflow.obj_type);
    }
    return NimBLEDeviceCallbacks::onStoreStatus(event, arg);
  }
} storeReporter;

HostAddress hostAddress(const NimBLEAddress &address) {
  HostAddress out;
  out.type = address.getType();
  memcpy(out.value, address.getVal(), sizeof(out.value));
  return out;
}

}  // namespace

void HostManager::begin() {
  NimBLEDevice::setDeviceCallbacks(&storeReporter);
  logStoreChanges();
  // Read before any slot changes which address is in use.
  memcpy(builtIn_, NimBLEDevice::getAddress().getVal(), sizeof(builtIn_));

  HostAddress bonded[CONFIG_BT_NIMBLE_MAX_BONDS];
  uint8_t bonds = 0;
  for (int i = 0; i < NimBLEDevice::getNumBonds() && bonds < CONFIG_BT_NIMBLE_MAX_BONDS; ++i) {
    bonded[bonds++] = hostAddress(NimBLEDevice::getBondedAddress(i));
  }

  if (!store_.begin(kNamespace, false)) LOGF("hosts", "ERROR: cannot open storage");
  HostList::Data data;
  if (store_.getBytesLength(kKey) == sizeof(data) &&
      store_.getBytes(kKey, &data, sizeof(data)) == sizeof(data) && list_.restore(data)) {
    saved_ = data;
    list_.prune(bonded, bonds);
  } else {
    list_.adoptLegacy(bonded, bonds);
    if (bonds > 0) LOGF("hosts", "%u earlier pairing(s), first to connect takes slot 1", bonds);
  }
  list_.openPairingIfEmpty();
  saveIfChanged();

  for (uint8_t slot = 0; slot < HostList::kSlots; ++slot) {
    if (list_.used(slot)) {
      LOGF("hosts", "slot %u: %s%s", slot + 1, list_.name(slot),
           slot == list_.active() ? " (chosen)" : "");
    }
  }
  advertise();
}

void HostManager::saveIfChanged() {
  if (memcmp(&saved_, &list_.data(), sizeof(saved_)) == 0) return;
  saved_ = list_.data();
  if (store_.putBytes(kKey, &saved_, sizeof(saved_)) != sizeof(saved_)) {
    LOGF("hosts", "ERROR: could not save the device list");
  }
}

// Removes the pairings of strangers and forgotten devices. Only works while
// neither connected to them nor advertising.
void HostManager::deleteUnknownBonds() {
  for (int i = NimBLEDevice::getNumBonds() - 1; i >= 0; --i) {
    const NimBLEAddress address = NimBLEDevice::getBondedAddress(i);
    if (list_.knows(hostAddress(address))) continue;
    LOGF("hosts", "%s the pairing of %s",
         NimBLEDevice::deleteBond(address) ? "deleted" : "ERROR: could not delete",
         address.toString().c_str());
  }
}

void HostManager::advertise() {
  advertisedAt_ = millis();
  NimBLEAdvertising *advertising = NimBLEDevice::getAdvertising();
  if (advertising->isAdvertising()) advertising->stop();
  deleteUnknownBonds();

  const uint8_t slot = list_.current();
  uint8_t own[6];
  bool addressSet;
  if (list_.ownAddress(slot, builtIn_, own)) {
    addressSet = NimBLEDevice::setOwnAddr(own) &&
                 NimBLEDevice::setOwnAddrType(BLE_OWN_ADDR_RANDOM);
  } else {
    addressSet = NimBLEDevice::setOwnAddrType(BLE_OWN_ADDR_PUBLIC);
  }
  // Only pairing mode appears in a device's "add device" list. Saved devices
  // find the board by its address either way.
  const bool modeSet =
      advertising->setDiscoverableMode(list_.pairing() ? BLE_GAP_DISC_MODE_GEN
                                                       : BLE_GAP_DISC_MODE_NON) &&
      advertising->refreshAdvertisingData();
  needsRestart_ = !(addressSet && modeSet && advertising->start());
  wasAdvertising_ = advertising->isAdvertising();
  activeAt_ = millis();
  if (needsRestart_) {
    LOGF("hosts", "ERROR: could not advertise for slot %u, retrying", slot + 1);
  } else {
    LOGF("hosts", "advertising for slot %u (%s)%s", slot + 1,
         list_.pairing() ? "pairing mode"
                         : (list_.used(slot) ? list_.name(slot) : "earlier pairing"),
         wasAdvertising_ ? "" : ", but it is not running");
  }
}

void HostManager::restart() {
  needsRestart_ = true;
  advertisedAt_ = millis() - kRetryMs;  // no waiting
  NimBLEDevice::getAdvertising()->stop();
  wasAdvertising_ = false;  // stopped on purpose
  if (keyboard_.connected()) {
    dropping_ = true;
    droppedAt_ = millis();
    keyboard_.disconnect();
  }
}

void HostManager::switchTo(uint8_t slot) {
  const bool unchanged = !list_.pairing() && slot == list_.active();
  if (!list_.switchTo(slot)) return;
  LOGF("hosts", "chose slot %u (%s)", slot + 1, list_.name(slot));
  saveIfChanged();
  if (!unchanged) restart();
}

bool HostManager::startPairing() {
  if (!list_.startPairing()) return false;
  timedPairing_ = true;
  pairingStartedAt_ = millis();
  resultPending_ = false;
  LOGF("hosts", "pairing mode, slot %u", list_.current() + 1);
  restart();
  return true;
}

void HostManager::cancelPairing() {
  if (!list_.pairing()) return;
  list_.cancelPairing();
  list_.openPairingIfEmpty();
  timedPairing_ = false;
  LOGF("hosts", "pairing mode ended");
  restart();
}

void HostManager::forget(uint8_t slot) {
  const bool inUse = slot == list_.current();
  if (!list_.forget(slot)) return;
  LOGF("hosts", "forgot slot %u", slot + 1);
  list_.openPairingIfEmpty();
  saveIfChanged();
  // Otherwise its pairing is deleted at the next restart of advertising.
  if (inUse || list_.pairing() || !keyboard_.connected()) restart();
}

uint32_t HostManager::pairingSecondsLeft() const {
  if (!list_.pairing() || !timedPairing_) return 0;
  const uint32_t elapsed = millis() - pairingStartedAt_;
  return elapsed >= pairingTimeoutMs_ ? 0 : (pairingTimeoutMs_ - elapsed + 999) / 1000;
}

bool HostManager::takePairingResult(bool &paired) {
  if (!resultPending_) return false;
  resultPending_ = false;
  paired = resultPaired_;
  return true;
}

void HostManager::decide(const BleKeyboardOutput::Peer &peer) {
  const bool wasPairing = list_.pairing();
  const HostList::Verdict verdict = list_.secured(hostAddress(peer.identity), peer.bonded);
  if (verdict == HostList::Verdict::Rejected) {
    LOGF("hosts", "refused %s: not the device for slot %u", peer.identity.toString().c_str(),
         list_.current() + 1);
    restart();
    return;
  }
  if (verdict == HostList::Verdict::Saved) {
    LOGF("hosts", "saved %s in slot %u", peer.identity.toString().c_str(), list_.active() + 1);
    saveIfChanged();
    if (wasPairing) {
      timedPairing_ = false;
      resultPending_ = resultPaired_ = true;
    }
  }
  keyboard_.accept();
}

// Logs what the Bluetooth library holds about paired devices, whenever it
// changes. Addresses and counts only, never keys.
void HostManager::logStoreChanges() {
  storeCheckedAt_ = millis();
  ble_addr_t peers[CONFIG_BT_NIMBLE_MAX_BONDS];
  int ours = 0, theirs = 0, subscriptions = 0, addresses = 0;
  if (ble_store_util_bonded_peers(peers, &ours, CONFIG_BT_NIMBLE_MAX_BONDS) != 0) return;
  ble_store_util_count(BLE_STORE_OBJ_TYPE_PEER_SEC, &theirs);
  ble_store_util_count(BLE_STORE_OBJ_TYPE_CCCD, &subscriptions);
  ble_store_util_count(BLE_STORE_OBJ_TYPE_PEER_ADDR, &addresses);

  String now = "keys: ours " + String(ours) + ", theirs " + String(theirs) + ", subscriptions " +
               String(subscriptions) + ", address records " + String(addresses) + " |";
  for (int i = 0; i < ours; ++i) {
    now += " ";
    now += NimBLEAddress(peers[i]).toString().c_str();
  }
  if (now == lastStore_) return;
  lastStore_ = now;
  LOGF("store", "%s", now.c_str());
}

// Says whether a key is stored for the device that has just formed a link.
void HostManager::logLinkKey(uint16_t handle) {
  ble_gap_conn_desc description;
  if (ble_gap_conn_find(handle, &description) != 0) return;
  ble_store_key_sec key = {};
  key.peer_addr = description.peer_id_addr;
  ble_store_value_sec value = {};
  const bool found = ble_store_read_our_sec(&key, &value) == 0;
  LOGF("store", "link from %s (type %u): %s",
       NimBLEAddress(description.peer_id_addr).toString().c_str(),
       description.peer_id_addr.type, found ? "its key is stored" : "NO KEY STORED for it");
}

void HostManager::poll() {
  if (millis() - storeCheckedAt_ >= kStoreCheckMs) logStoreChanges();

  const bool connected = keyboard_.connected();
  if (connected && !wasConnected_) connectedAt_ = millis();
  wasConnected_ = connected;
  if (keyboard_.disconnects() != seenDisconnects_) {
    seenDisconnects_ = keyboard_.disconnects();
    needsRestart_ = true;
  }

  BleKeyboardOutput::Peer peer;
  if (!dropping_ && keyboard_.takeSecured(peer) && keyboard_.connected()) decide(peer);

  if (list_.pairing() && timedPairing_ && millis() - pairingStartedAt_ >= pairingTimeoutMs_) {
    cancelPairing();
    resultPending_ = true;
    resultPaired_ = false;
  }

  // Read after the steps above, which record times of their own.
  const uint32_t now = millis();
  if (keyboard_.connected()) {
    const bool stalled = !dropping_ && !keyboard_.accepted() &&
                         now - connectedAt_ >= securityTimeoutMs_;
    if (stalled) LOGF("hosts", "the device did not pair in time");
    if (stalled || (dropping_ && now - droppedAt_ >= kRetryMs)) {
      dropping_ = true;
      droppedAt_ = now;
      keyboard_.disconnect();
    }
    // The name arrives a little after the connection.
    if (keyboard_.accepted() && keyboard_.hostName().length() > 0 &&
        list_.setName(list_.active(), keyboard_.hostName().c_str())) {
      saveIfChanged();
    }
    return;
  }

  dropping_ = false;
  keepAdvertising(now);
}

void HostManager::keepAdvertising(uint32_t now) {
  const bool advertising = NimBLEDevice::getAdvertising()->isAdvertising();
  uint16_t handle;
  const bool link = findLink(handle);
  if (wasAdvertising_ && !advertising) {
    LOGF("hosts", "advertising ended after %lu ms, %s",
         static_cast<unsigned long>(now - advertisedAt_),
         link ? "a link has formed" : "with no link");
  }
  wasAdvertising_ = advertising;

  // Restarting now would change the address and delete new pairings under a
  // connection that is being set up.
  if (link) {
    if (!hadLink_) {
      linkAt_ = now;
      logLinkKey(handle);
    }
    hadLink_ = true;
    activeAt_ = now;
    if (now - linkAt_ >= securityTimeoutMs_) {
      LOGF("hosts", "closing a link that was never completed");
      ble_gap_terminate(handle, BLE_ERR_REM_USER_CONN_TERM);
      linkAt_ = now;
    }
    return;
  }
  hadLink_ = false;

  if (advertising) activeAt_ = now;
  const bool stopped = !advertising && now - activeAt_ >= kStoppedMs;
  if ((needsRestart_ || stopped) && now - advertisedAt_ >= kRetryMs) advertise();
}
