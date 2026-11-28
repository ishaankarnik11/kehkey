// Plays a WAV file from the board's flash as if it were being spoken: each
// chunk becomes available only when its moment has passed.
#pragma once

#include <LittleFS.h>

#include "audio/PcmSource.h"

class WavFileSource : public PcmSource {
 public:
  explicit WavFileSource(const char *path) : path_(path) {}

  // Mounts the file system and checks the file.
  bool begin();

  bool start() override;
  size_t read(uint8_t *buffer, size_t maxBytes) override;
  bool finished() const override { return failed_ || sent_ >= dataBytes_; }
  bool failed() const override { return failed_; }
  void stop() override { file_.close(); }
  uint32_t lagMs() const override;

 private:
  // Opens the file and leaves it at the first audio sample.
  bool openAtAudio();
  // Returns nullptr on success, otherwise why the file cannot be used.
  const char *readHeader();

  const char *const path_;
  bool mounted_ = false;
  bool failed_ = false;
  File file_;
  uint32_t dataBytes_ = 0;
  uint32_t sent_ = 0;
  uint32_t startedAt_ = 0;
};
