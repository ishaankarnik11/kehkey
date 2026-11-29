// An analog microphone module (MAX4466) read by the ESP32's own ADC, using the
// I2S peripheral and DMA.
//
// The ADC is sampled at 32 kHz and each pair is averaged to give 16 kHz. This
// is not a choice: the ESP32 cannot clock the ADC at 16 kHz this way (asking
// for it produced about 88 kHz). A digital I2S mic would not need it.
//
// A task of its own captures all the time. Audio is kept only while recording,
// in a buffer that rides out short network stalls.
#pragma once

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/stream_buffer.h>

#include <atomic>

#include "audio/PcmSource.h"
#include "audio/SpikeFilter.h"

class AnalogMic : public PcmSource {
 public:
  struct Settings {
    uint8_t pin;            // must be an ADC1 pin: GPIO32 to GPIO39
    size_t bufferBytes;     // audio held while the network is slow
    size_t chunkBytes;      // read() returns this much until the recording ends
    float gain;             // software gain, 1.0 maps the ADC range to full scale
    uint32_t tailMs;        // recorded after release, so the last word is whole
    float spikeFactor;      // see SpikeFilter; 0 turns it off
    int spikeFloor;
  };

  explicit AnalogMic(const Settings &settings)
      : settings_(settings), filter_(settings.spikeFactor, settings.spikeFloor) {}

  // Sets up the ADC and starts the capture task.
  bool begin();

  bool start() override;
  void endRecording() override;
  size_t read(uint8_t *buffer, size_t maxBytes) override;
  bool finished() const override;
  bool failed() const override { return !ready_; }
  void stop() override;
  uint32_t lagMs() const override;

 private:
  static constexpr size_t kBlockSamples = SpikeFilter::kMaxBlock;  // 16 ms
  static constexpr size_t kOversample = 2;      // ADC readings per output sample

  // Loudness figures over a stretch of audio.
  struct Levels {
    uint64_t squares = 0;
    uint32_t samples = 0;
    uint32_t clipped = 0;
    int32_t peak = 0;
    void add(int32_t sample, bool isClipped);
  };

  static void run(void *self);
  void capture();
  // Turns `samples` * kOversample ADC readings into `samples` of audio.
  void convert(size_t samples);
  void keep(size_t samples);
  void bootCheck(size_t samples);

  const Settings settings_;
  SpikeFilter filter_;
  uint32_t replacedAtStart_ = 0;
  StreamBufferHandle_t buffer_ = nullptr;
  bool ready_ = false;
  std::atomic<bool> recording_{false};
  std::atomic<bool> ending_{false};
  std::atomic<uint32_t> endAt_{0};

  uint16_t raw_[kBlockSamples * kOversample];
  int16_t pcm_[kBlockSamples];
  int32_t centre_ = 2048 << 8;  // running DC level of the ADC, 8 extra bits
  bool centreKnown_ = false;

  // Current recording.
  Levels total_;
  Levels second_;
  Levels block_;
  uint32_t droppedSamples_ = 0;
  uint32_t startedAt_ = 0;

  // Start-up check.
  uint32_t checkStartedAt_ = 0;
  uint32_t checkSamples_ = 0;
  Levels check_;
  int32_t checkLowest_ = 4095;  // raw ADC readings seen during the check
  int32_t checkHighest_ = 0;
  bool checked_ = false;
};
