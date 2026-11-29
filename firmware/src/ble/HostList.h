// The saved devices and which of them may connect. Each of the three slots has
// its own Bluetooth address, so only the device paired with the slot in use
// tries to connect. Plain C++, so it can be tested on a computer.
#pragma once

#include <stdint.h>

// A device's Bluetooth identity.
struct HostAddress {
  uint8_t type = 0;  // odd is random, even is public
  uint8_t value[6] = {};

  bool operator==(const HostAddress &other) const;
};

class HostList {
 public:
  static constexpr uint8_t kSlots = 3;
  static constexpr uint8_t kNameLength = 16;
  static constexpr uint8_t kVersion = 1;

  // What is kept in flash. Bytes only, so it can be stored and compared as is.
  struct Slot {
    uint8_t used;
    uint8_t generation;  // goes up when forgotten, giving the slot a new address
    HostAddress address;
    char name[kNameLength + 1];
  };
  struct Data {
    uint8_t version;
    uint8_t active;
    Slot slots[kSlots];
    // Devices paired by earlier firmware, which kept only one address. The first
    // of them to connect takes the first slot.
    uint8_t legacyCount;
    HostAddress legacy[kSlots];
  };

  enum class Verdict { Accepted, Saved, Rejected };

  HostList();

  const Data &data() const { return data_; }
  // False if the stored data is unusable; the list is then unchanged.
  bool restore(const Data &data);
  void adoptLegacy(const HostAddress *addresses, uint8_t count);
  // Empties the slots of devices that no longer have a stored pairing.
  void prune(const HostAddress *bonded, uint8_t count);

  bool used(uint8_t slot) const { return slot < kSlots && data_.slots[slot].used; }
  const char *name(uint8_t slot) const { return slot < kSlots ? data_.slots[slot].name : ""; }
  uint8_t usedMask() const;
  uint8_t active() const { return data_.active; }
  bool pairing() const { return pairingSlot_ >= 0; }
  // The slot whose address is advertised now.
  uint8_t current() const { return pairing() ? pairingSlot_ : data_.active; }
  // True if this device's stored pairing must be kept.
  bool knows(const HostAddress &address) const;

  // Pairs into a free slot. False if there is none.
  bool startPairing();
  void cancelPairing() { pairingSlot_ = -1; }
  // With no saved device at all, pairing is open without asking.
  void openPairingIfEmpty();
  bool switchTo(uint8_t slot);
  bool forget(uint8_t slot);
  // Decides about a device whose connection has just been encrypted.
  Verdict secured(const HostAddress &peer, bool bonded);
  // True if the stored name changed.
  bool setName(uint8_t slot, const char *name);
  // Fills `out` with the slot's own address and returns true, or returns false
  // for the board's built-in address.
  bool ownAddress(uint8_t slot, const uint8_t (&builtIn)[6], uint8_t (&out)[6]) const;

 private:
  void clear(uint8_t slot);

  Data data_;
  int8_t pairingSlot_ = -1;
};
