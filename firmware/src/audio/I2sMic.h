// A digital I2S microphone (INMP441).
//
// The mic drives one of the two I2S slots, chosen by its L/R pin. Both are read
// and the one carrying a signal is used, because the ESP32 driver is not
// consistent about which is which.
//
// A task of its own captures all the time. Audio is kept only while recording,
// in a buffer that rides out short network stalls.
#pragma once

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/stream_buffer.h>

#include <atomic>

#include "audio/PcmSource.h"

class I2sMic : public PcmSource {
 public:
  struct Settings {
    uint8_t sck;         // bit clock, from the ESP32
    uint8_t ws;          // word select, from the ESP32
    uint8_t sd;          // data, from the mic
    size_t bufferBytes;  // audio held while the network is slow
    size_t chunkBytes;   // read() returns this much until the recording ends
    float gain;          // 1.0 keeps the mic's full scale; speech needs more
    uint32_t tailMs;     // recorded after release, so the last word is whole
  };

  explicit I2sMic(const Settings &settings) : settings_(settings) {}

  // Sets up I2S and starts the capture task.
  bool begin();

  bool start() override;
  void endRecording() override;
  size_t read(uint8_t *buffer, size_t maxBytes) override;
  bool finished() const override;
  bool failed() const override { return !ready_; }
  void stop() override;
  uint32_t lagMs() const override;

 private:
  static constexpr size_t kBlockSamples = 128;  // 8 ms
  static constexpr size_t kSlots = 2;

  // Loudness figures over a stretch of audio.
  struct Levels {
    uint64_t squares = 0;
    uint32_t samples = 0;
    uint32_t clipped = 0;
    int32_t peak = 0;
    void add(int32_t sample, bool isClipped);
    void add(const Levels &other);
  };

  // What one slot has carried, to tell the mic's slot from the empty one.
  struct Slot {
    double sum = 0;
    double squares = 0;
    uint32_t zeros = 0;
    uint32_t samples = 0;
    float level() const;  // variation around the average, in 24-bit units
  };

  // The unprocessed 24-bit values of one slot, for finding wiring faults.
  struct Raw {
    int32_t lowest = INT32_MAX;
    int32_t highest = INT32_MIN;
    uint32_t changes = 0;  // samples that differ from the one before
    int32_t last = 0;
  };

  static void run(void *self);
  void capture();
  // Logs the raw values of both slots once a second, at start-up and while
  // recording.
  void reportRaw(size_t samples);
  void chooseSlot(size_t samples);
  // Turns one slot of the I2S words into `samples` of audio.
  void convert(size_t samples);
  void keep(size_t samples);
  void bootCheck(size_t samples);

  const Settings settings_;
  StreamBufferHandle_t buffer_ = nullptr;
  bool ready_ = false;
  std::atomic<bool> recording_{false};
  std::atomic<bool> ending_{false};
  std::atomic<uint32_t> endAt_{0};

  int32_t raw_[kBlockSamples * kSlots];
  int16_t pcm_[kBlockSamples];
  int32_t centre_ = 0;  // running DC level, in 24-bit units
  bool centreKnown_ = false;
  uint8_t slot_ = 0;

  // Choosing the slot.
  uint32_t startedCaptureAt_ = 0;
  Slot slots_[kSlots];
  bool slotChosen_ = false;

  // Current recording.
  Levels total_;
  Levels second_;
  Levels block_;
  uint32_t droppedSamples_ = 0;
  uint32_t startedAt_ = 0;

  Raw rawSeen_[kSlots];
  uint32_t rawSamples_ = 0;

  // Start-up check.
  uint32_t checkStartedAt_ = 0;
  uint32_t checkSamples_ = 0;
  Levels check_;
  bool checked_ = false;
};
