// Keeps the chosen speech-to-text service in flash, so it survives a restart.
#pragma once

#include <Arduino.h>

namespace service_store {

// "" if none was ever chosen.
String load();
void save(const char *id);

}  // namespace service_store
