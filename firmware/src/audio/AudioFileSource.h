// A finished recording that is uploaded in one request, read in small pieces.
// Live and streamed audio (phases 3 and 4) get their own source interface.
#pragma once

#include <Arduino.h>

class AudioFileSource {
 public:
  virtual ~AudioFileSource() = default;

  // Positions the stream at the start. Logs the reason on failure.
  virtual bool open() = 0;
  virtual Stream &stream() = 0;
  virtual size_t size() = 0;
  virtual const char *contentType() const = 0;
  virtual void close() = 0;
};
