// Keeps the chosen talk mode in flash, so it survives a restart.
#pragma once

namespace mode_store {

// False, for hold to talk, if none was ever chosen.
bool loadDictation();
void saveDictation(bool dictation);

}  // namespace mode_store
