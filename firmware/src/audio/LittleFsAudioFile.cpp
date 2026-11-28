#include "audio/LittleFsAudioFile.h"

#include "diag/Log.h"

bool LittleFsAudioFile::begin() {
  // Never format on failure: that would silently hide a missing upload.
  mounted_ = LittleFS.begin(false);
  if (!mounted_) {
    LOGF("file", "ERROR: no file system. Run: pio run -t uploadfs");
    return false;
  }
  if (!open()) return false;
  LOGF("file", "%s is ready, %u bytes", path_, static_cast<unsigned>(size()));
  close();
  return true;
}

bool LittleFsAudioFile::open() {
  if (!mounted_) {
    LOGF("file", "ERROR: no file system. Run: pio run -t uploadfs");
    return false;
  }
  file_ = LittleFS.open(path_, "r");
  if (!file_ || file_.size() == 0) {
    LOGF("file", "ERROR: %s is missing or empty. Run: pio run -t uploadfs", path_);
    file_.close();
    return false;
  }
  return true;
}
