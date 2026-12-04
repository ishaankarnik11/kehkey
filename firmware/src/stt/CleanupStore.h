// Keeps the chosen cleanup level in flash, so it survives a restart.
#pragma once

#include <stdint.h>

namespace cleanup_store {

// cleanup::kServerDefault if none was ever chosen.
uint8_t load();
void save(uint8_t level);

}  // namespace cleanup_store
