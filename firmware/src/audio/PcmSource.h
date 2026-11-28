// Audio in the streaming format that arrives over time, like a microphone.
// Phase 3 reads a WAV file at real-time speed; phase 4 reads the live mic.
#pragma once

#include <stddef.h>
#include <stdint.h>

class PcmSource {
 public:
  virtual ~PcmSource() = default;

  // Begins a new recording. Logs the reason on failure.
  virtual bool start() = 0;
  // Copies audio that is available now. Returns the byte count, 0 if none yet.
  virtual size_t read(uint8_t *buffer, size_t maxBytes) = 0;
  // True once no more audio will come.
  virtual bool finished() const = 0;
  // True if the recording ended early because of an error.
  virtual bool failed() const = 0;
  virtual void stop() = 0;
  // How far reading is behind real time.
  virtual uint32_t lagMs() const = 0;
};
