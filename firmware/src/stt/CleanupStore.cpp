#include "stt/CleanupStore.h"

#include <Preferences.h>

#include "diag/Log.h"
#include "stt/Cleanup.h"

namespace {
constexpr char kNamespace[] = "cleanup";
constexpr char kKey[] = "level";
}  // namespace

namespace cleanup_store {

uint8_t load() {
  Preferences store;
  // Opened for writing so that a first start does not report a missing store.
  if (!store.begin(kNamespace, false)) return cleanup::kServerDefault;
  const uint8_t level = store.isKey(kKey) ? store.getUChar(kKey, 0) : cleanup::kServerDefault;
  store.end();
  return level <= cleanup::kSmart ? level : cleanup::kServerDefault;
}

void save(uint8_t level) {
  Preferences store;
  if (!store.begin(kNamespace, false) || store.putUChar(kKey, level) == 0) {
    LOGF("cleanup", "ERROR: could not save the cleanup level");
  }
  store.end();
}

}  // namespace cleanup_store
