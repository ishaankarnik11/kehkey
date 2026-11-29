#include "audio/I2sMic.h"

#include <driver/gpio.h>
#include <driver/i2s.h>
#include <freertos/task.h>
#include <math.h>

#include "audio/AudioFormat.h"
#include "diag/Log.h"

namespace {

constexpr i2s_port_t kPort = I2S_NUM_0;
constexpr int kDmaBuffers = 6;
constexpr uint32_t kTaskStackBytes = 4096;
constexpr UBaseType_t kTaskPriority = 4;  // above the loop and typing
constexpr int32_t kFullScale = 32700;
// The DC level follows slowly (about 10 Hz), so speech is not affected.
constexpr int kCentreShift = 8;
// The mic sends zeros while it wakes up, so slots are compared after that.
constexpr uint32_t kWakeMs = 500;
constexpr uint32_t kCompareMs = 500;
// Start-up check: wait until Bluetooth and Wi-Fi have started, then measure.
constexpr uint32_t kSettleMs = 4000;
constexpr uint32_t kCheckMs = 2000;

// Loudness relative to full scale, in decibels (0 is the maximum).
float toDb(float amplitude, float fullScale = 32768.0f) {
  return 20.0f * log10f(max(amplitude, 1.0f) / fullScale);
}

}  // namespace

void I2sMic::Levels::add(int32_t sample, bool isClipped) {
  squares += static_cast<int64_t>(sample) * sample;
  ++samples;
  if (isClipped) ++clipped;
  peak = max(peak, static_cast<int32_t>(abs(sample)));
}

void I2sMic::Levels::add(const Levels &other) {
  squares += other.squares;
  samples += other.samples;
  clipped += other.clipped;
  peak = max(peak, other.peak);
}

float I2sMic::Slot::level() const {
  if (samples == 0) return 0;
  const double mean = sum / samples;
  return sqrtf(static_cast<float>(max(squares / samples - mean * mean, 0.0)));
}

bool I2sMic::begin() {
  buffer_ = xStreamBufferCreate(settings_.bufferBytes, 1);
  if (buffer_ == nullptr) {
    LOGF("mic", "ERROR: not enough memory for a %u byte audio buffer",
         static_cast<unsigned>(settings_.bufferBytes));
    return false;
  }

  i2s_config_t config = {};
  config.mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_RX);
  config.sample_rate = audio::kSampleRate;
  config.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;  // the mic sends 24 of them
  config.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  // The mic sends standard I2S, but the ESP32 reads it one bit late in the
  // driver's "I2S" mode (measured: the lowest bit was always 0). This mode
  // lines up.
  config.communication_format = I2S_COMM_FORMAT_STAND_MSB;
  config.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
  config.dma_buf_count = kDmaBuffers;
  config.dma_buf_len = kBlockSamples;

  i2s_pin_config_t wiring = {};
  wiring.mck_io_num = I2S_PIN_NO_CHANGE;  // 0 would drive the BOOT button's pin
  wiring.bck_io_num = settings_.sck;
  wiring.ws_io_num = settings_.ws;
  wiring.data_out_num = I2S_PIN_NO_CHANGE;
  wiring.data_in_num = settings_.sd;

  if (i2s_driver_install(kPort, &config, 0, nullptr) != ESP_OK ||
      i2s_set_pin(kPort, &wiring) != ESP_OK) {
    LOGF("mic", "ERROR: could not set up I2S");
    return false;
  }
  // The datasheet asks for a resistor that empties the data line while the mic
  // is not driving it. Set after i2s_set_pin, which resets the pin.
  gpio_set_pull_mode(static_cast<gpio_num_t>(settings_.sd), GPIO_PULLDOWN_ONLY);
  if (xTaskCreatePinnedToCore(run, "mic", kTaskStackBytes, this, kTaskPriority, nullptr,
                              ARDUINO_RUNNING_CORE) != pdPASS) {
    LOGF("mic", "ERROR: could not start the capture task");
    return false;
  }
  ready_ = true;
  LOGF("mic", "digital mic: SCK GPIO%u, WS GPIO%u, SD GPIO%u, buffer %u ms. Stay quiet for the check",
       settings_.sck, settings_.ws, settings_.sd,
       static_cast<unsigned>(settings_.bufferBytes / audio::kBytesPerMs));
  return true;
}

bool I2sMic::start() {
  if (!ready_) {
    LOGF("mic", "ERROR: the microphone did not start");
    return false;
  }
  recording_ = false;
  xStreamBufferReset(buffer_);
  total_ = Levels();
  second_ = Levels();
  droppedSamples_ = 0;
  ending_ = false;
  startedAt_ = millis();
  recording_ = true;
  return true;
}

void I2sMic::endRecording() {
  if (!recording_ || ending_) return;
  endAt_ = millis() + settings_.tailMs;
  ending_ = true;
}

size_t I2sMic::read(uint8_t *buffer, size_t maxBytes) {
  if (buffer_ == nullptr) return 0;
  const size_t wanted = min(maxBytes, settings_.chunkBytes);
  const size_t available = xStreamBufferBytesAvailable(buffer_);
  // Wait for a whole chunk, except for the last piece after release.
  if (available == 0 || (available < wanted && recording_)) return 0;
  return xStreamBufferReceive(buffer_, buffer, min(wanted, available), 0);
}

bool I2sMic::finished() const {
  return !recording_ && (buffer_ == nullptr || xStreamBufferIsEmpty(buffer_) == pdTRUE);
}

uint32_t I2sMic::lagMs() const {
  return buffer_ ? xStreamBufferBytesAvailable(buffer_) / audio::kBytesPerMs : 0;
}

void I2sMic::stop() {
  recording_ = false;
  if (total_.samples == 0) return;
  const uint32_t elapsed = millis() - startedAt_;
  const uint32_t captured = total_.samples * 1000ULL / audio::kSampleRate;
  const float rms = sqrtf(static_cast<float>(total_.squares) / total_.samples);
  LOGF("mic", "recording: %lu ms of audio (button to end of stream %lu ms)",
       static_cast<unsigned long>(captured), static_cast<unsigned long>(elapsed));
  LOGF("mic", "level: average %.0f dB, peak %.0f dB, clipped %lu samples, lost %lu ms",
       toDb(rms), toDb(total_.peak), static_cast<unsigned long>(total_.clipped),
       static_cast<unsigned long>(droppedSamples_ * 1000ULL / audio::kSampleRate));
  total_ = Levels();
}

void I2sMic::run(void *self) { static_cast<I2sMic *>(self)->capture(); }

void I2sMic::capture() {
  startedCaptureAt_ = millis();
  for (;;) {
    size_t bytes = 0;
    if (i2s_read(kPort, raw_, sizeof(raw_), &bytes, portMAX_DELAY) != ESP_OK) continue;
    const size_t samples = bytes / (sizeof(raw_[0]) * kSlots);
    if (!slotChosen_) chooseSlot(samples);
    reportRaw(samples);
    convert(samples);
    if (!checked_) bootCheck(samples);
    if (recording_) keep(samples);
  }
}

void I2sMic::chooseSlot(size_t samples) {
  const uint32_t elapsed = millis() - startedCaptureAt_;
  if (elapsed < kWakeMs) return;
  for (size_t slot = 0; slot < kSlots; ++slot) {
    Slot &seen = slots_[slot];
    for (size_t i = 0; i < samples; ++i) {
      const int32_t value = raw_[i * kSlots + slot] >> 8;
      seen.sum += value;
      seen.squares += static_cast<double>(value) * value;
      if (value == 0) ++seen.zeros;
      ++seen.samples;
    }
  }
  if (elapsed < kWakeMs + kCompareMs) return;

  slotChosen_ = true;
  const float first = slots_[0].level();
  const float second = slots_[1].level();
  slot_ = second > first ? 1 : 0;
  centreKnown_ = false;
  for (size_t slot = 0; slot < kSlots; ++slot) {
    const Slot &seen = slots_[slot];
    LOGF("mic", "check: slot %u level %.0f dB, %u%% zeros%s", static_cast<unsigned>(slot),
         toDb(seen.level(), 8388608.0f),
         static_cast<unsigned>(seen.samples ? seen.zeros * 100ULL / seen.samples : 0),
         slot == slot_ ? " (used)" : "");
  }
  if (slots_[slot_].level() < 2.0f) {
    LOGF("mic", "WARNING: no signal. Check SD to GPIO%u, SCK to GPIO%u, WS to GPIO%u, VDD and GND",
         settings_.sd, settings_.sck, settings_.ws);
  }
}

void I2sMic::reportRaw(size_t samples) {
  for (size_t slot = 0; slot < kSlots; ++slot) {
    Raw &seen = rawSeen_[slot];
    for (size_t i = 0; i < samples; ++i) {
      const int32_t value = raw_[i * kSlots + slot] >> 8;
      seen.lowest = min(seen.lowest, value);
      seen.highest = max(seen.highest, value);
      if (value != seen.last) ++seen.changes;
      seen.last = value;
    }
  }
  rawSamples_ += samples;
  if (rawSamples_ < audio::kSampleRate) return;

  // While idle, only the first few seconds after start-up are of interest.
  if (!checked_ || recording_) {
    for (size_t slot = 0; slot < kSlots; ++slot) {
      const Raw &seen = rawSeen_[slot];
      LOGF("mic", "raw slot %u: %ld to %ld, changed %u%% of samples, last word 0x%08lX",
           static_cast<unsigned>(slot), static_cast<long>(seen.lowest),
           static_cast<long>(seen.highest),
           static_cast<unsigned>(seen.changes * 100ULL / rawSamples_),
           static_cast<unsigned long>(raw_[(samples - 1) * kSlots + slot]));
    }
  }
  rawSamples_ = 0;
  for (Raw &seen : rawSeen_) {
    const int32_t last = seen.last;
    seen = Raw();
    seen.last = last;
  }
}

// Turns the mic's 24-bit samples into signed 16-bit audio centred on zero.
void I2sMic::convert(size_t samples) {
  if (!centreKnown_ && samples > 0) {
    int64_t sum = 0;
    for (size_t i = 0; i < samples; ++i) sum += raw_[i * kSlots + slot_] >> 8;
    centre_ = static_cast<int32_t>(sum / static_cast<int64_t>(samples));
    centreKnown_ = true;
  }

  const float scale = settings_.gain / 256.0f;  // 24-bit to 16-bit
  block_ = Levels();
  for (size_t i = 0; i < samples; ++i) {
    // The top 24 bits of each 32-bit word hold the sample.
    const int32_t value = raw_[i * kSlots + slot_] >> 8;
    centre_ += (value - centre_) >> kCentreShift;
    const int32_t scaled = static_cast<int32_t>((value - centre_) * scale);
    pcm_[i] = static_cast<int16_t>(constrain(scaled, -32768, 32767));
    block_.add(pcm_[i], abs(static_cast<int32_t>(pcm_[i])) >= kFullScale);
  }
}

void I2sMic::keep(size_t samples) {
  if (ending_ && static_cast<int32_t>(millis() - endAt_) >= 0) {
    recording_ = false;
    return;
  }
  const size_t bytes = samples * sizeof(pcm_[0]);
  // Whole blocks only, so a full buffer never leaves half a sample.
  if (xStreamBufferSpacesAvailable(buffer_) >= bytes) {
    xStreamBufferSend(buffer_, pcm_, bytes, 0);
  } else {
    droppedSamples_ += samples;
  }

  total_.add(block_);
  second_.add(block_);
  if (second_.samples >= audio::kSampleRate) {
    const float rms = sqrtf(static_cast<float>(second_.squares) / second_.samples);
    LOGF("mic", "level: average %.0f dB, peak %.0f dB%s", toDb(rms), toDb(second_.peak),
         second_.clipped ? ", CLIPPING: lower kMicGain" : "");
    second_ = Levels();
  }
}

// Reports once how loud the room is and how fast samples arrive.
void I2sMic::bootCheck(size_t samples) {
  const uint32_t now = millis();
  if (checkStartedAt_ == 0) checkStartedAt_ = now + kSettleMs;
  if (static_cast<int32_t>(now - checkStartedAt_) < 0) return;

  checkSamples_ += samples;
  check_.add(block_);
  const uint32_t elapsed = now - checkStartedAt_;
  if (elapsed < kCheckMs) return;

  checked_ = true;
  const float rms = sqrtf(static_cast<float>(check_.squares) / check_.samples);
  LOGF("mic", "check: background %.0f dB, peak %.0f dB, %lu clipped, %lu samples per second",
       toDb(rms), toDb(check_.peak), static_cast<unsigned long>(check_.clipped),
       static_cast<unsigned long>(checkSamples_ * 1000ULL / elapsed));
}
