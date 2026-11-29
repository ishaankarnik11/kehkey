#include "modes/ModeStore.h"

#include <Preferences.h>

#include "diag/Log.h"

namespace {
constexpr char kNamespace[] = "mode";
constexpr char kKey[] = "dictation";
}  // namespace

namespace mode_store {

bool loadDictation() {
  Preferences store;
  // Opened for writing so that a first start does not report a missing store.
  if (!store.begin(kNamespace, false)) return false;
  const bool dictation = store.isKey(kKey) && store.getBool(kKey, false);
  store.end();
  return dictation;
}

void saveDictation(bool dictation) {
  Preferences store;
  if (!store.begin(kNamespace, false) || store.putBool(kKey, dictation) == 0) {
    LOGF("mode", "ERROR: could not save the talk mode");
  }
  store.end();
}

}  // namespace mode_store
