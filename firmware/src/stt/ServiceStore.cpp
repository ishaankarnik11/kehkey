#include "stt/ServiceStore.h"

#include <Preferences.h>

#include "diag/Log.h"

namespace {
constexpr char kNamespace[] = "stt";
constexpr char kKey[] = "service";
}  // namespace

namespace service_store {

String load() {
  Preferences store;
  // Opened for writing so that a first start does not report a missing store.
  if (!store.begin(kNamespace, false)) return "";
  const String id = store.isKey(kKey) ? store.getString(kKey, "") : String();
  store.end();
  return id;
}

void save(const char *id) {
  Preferences store;
  if (!store.begin(kNamespace, false) || store.putString(kKey, id) == 0) {
    LOGF("service", "ERROR: could not save the chosen service");
  }
  store.end();
}

}  // namespace service_store
