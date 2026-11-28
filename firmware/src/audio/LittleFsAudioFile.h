// An audio file stored in the board's flash (uploaded with pio run -t uploadfs).
#pragma once

#include <LittleFS.h>

#include "audio/AudioFileSource.h"

class LittleFsAudioFile : public AudioFileSource {
 public:
  LittleFsAudioFile(const char *path, const char *contentType)
      : path_(path), contentType_(contentType) {}

  // Mounts the file system and checks that the file is there.
  bool begin();

  bool open() override;
  Stream &stream() override { return file_; }
  size_t size() override { return file_.size(); }
  const char *contentType() const override { return contentType_; }
  void close() override { file_.close(); }

 private:
  const char *const path_;
  const char *const contentType_;
  bool mounted_ = false;
  File file_;
};
