#include "ble/HostList.h"

#include <string.h>

bool HostAddress::operator==(const HostAddress &other) const {
  return (type & 1) == (other.type & 1) && memcmp(value, other.value, sizeof(value)) == 0;
}

HostList::HostList() {
  memset(&data_, 0, sizeof(data_));
  data_.version = kVersion;
}

bool HostList::restore(const Data &data) {
  if (data.version != kVersion || data.active >= kSlots || data.legacyCount > kSlots) return false;
  data_ = data;
  for (Slot &slot : data_.slots) slot.name[kNameLength] = '\0';
  pairingSlot_ = -1;
  return true;
}

void HostList::adoptLegacy(const HostAddress *addresses, uint8_t count) {
  data_.legacyCount = count < kSlots ? count : kSlots;
  for (uint8_t i = 0; i < data_.legacyCount; ++i) data_.legacy[i] = addresses[i];
}

void HostList::prune(const HostAddress *bonded, uint8_t count) {
  for (uint8_t slot = 0; slot < kSlots; ++slot) {
    if (!used(slot)) continue;
    bool found = false;
    for (uint8_t i = 0; i < count; ++i) found = found || data_.slots[slot].address == bonded[i];
    if (!found) forget(slot);
  }
}

uint8_t HostList::usedMask() const {
  uint8_t mask = 0;
  for (uint8_t slot = 0; slot < kSlots; ++slot) {
    if (used(slot)) mask |= 1 << slot;
  }
  return mask;
}

bool HostList::knows(const HostAddress &address) const {
  for (uint8_t slot = 0; slot < kSlots; ++slot) {
    if (used(slot) && data_.slots[slot].address == address) return true;
  }
  for (uint8_t i = 0; i < data_.legacyCount; ++i) {
    if (data_.legacy[i] == address) return true;
  }
  return false;
}

bool HostList::startPairing() {
  for (uint8_t slot = 0; slot < kSlots; ++slot) {
    // The first slot is spoken for while an earlier pairing may still claim it.
    if (used(slot) || (slot == 0 && data_.legacyCount > 0)) continue;
    pairingSlot_ = slot;
    return true;
  }
  return false;
}

void HostList::openPairingIfEmpty() {
  if (!pairing() && usedMask() == 0 && data_.legacyCount == 0) startPairing();
}

bool HostList::switchTo(uint8_t slot) {
  if (!used(slot)) return false;
  pairingSlot_ = -1;
  data_.active = slot;
  return true;
}

void HostList::clear(uint8_t slot) {
  const uint8_t generation = data_.slots[slot].generation + 1;
  memset(&data_.slots[slot], 0, sizeof(Slot));
  data_.slots[slot].generation = generation;
}

bool HostList::forget(uint8_t slot) {
  if (!used(slot)) return false;
  clear(slot);
  if (data_.active == slot) {
    for (uint8_t other = 0; other < kSlots; ++other) {
      if (used(other)) {
        data_.active = other;
        break;
      }
    }
  }
  return true;
}

HostList::Verdict HostList::secured(const HostAddress &peer, bool bonded) {
  // Without a stored pairing there is nothing to recognise the device by later.
  if (!bonded) return Verdict::Rejected;

  uint8_t target;
  if (pairing()) {
    target = pairingSlot_;
    // A device has one stored pairing, so it can hold only one slot.
    for (uint8_t slot = 0; slot < kSlots; ++slot) {
      if (used(slot) && data_.slots[slot].address == peer) clear(slot);
    }
  } else if (used(data_.active)) {
    return data_.slots[data_.active].address == peer ? Verdict::Accepted : Verdict::Rejected;
  } else if (data_.active == 0 && data_.legacyCount > 0 && knows(peer)) {
    target = 0;
  } else {
    return Verdict::Rejected;
  }

  Slot &slot = data_.slots[target];
  slot.used = 1;
  slot.address = peer;
  memset(slot.name, 0, sizeof(slot.name));
  data_.active = target;
  if (target == 0) data_.legacyCount = 0;
  pairingSlot_ = -1;
  return Verdict::Saved;
}

bool HostList::setName(uint8_t slot, const char *name) {
  if (!used(slot)) return false;
  char next[kNameLength + 1] = {};
  strncpy(next, name, kNameLength);
  if (memcmp(next, data_.slots[slot].name, sizeof(next)) == 0) return false;
  memcpy(data_.slots[slot].name, next, sizeof(next));
  return true;
}

bool HostList::ownAddress(uint8_t slot, const uint8_t (&builtIn)[6], uint8_t (&out)[6]) const {
  const uint8_t generation = data_.slots[slot].generation;
  if (slot == 0 && generation == 0) return false;
  memcpy(out, builtIn, 6);
  out[0] ^= slot;
  out[1] ^= generation;
  out[5] |= 0xC0;  // marks a "random static" address
  return true;
}
