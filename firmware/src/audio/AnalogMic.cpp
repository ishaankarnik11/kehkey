#include "audio/AnalogMic.h"

#include <driver/adc.h>
#include <driver/i2s.h>
#include <freertos/task.h>
#include <math.h>

#include "audio/AudioFormat.h"
#include "diag/Log.h"

namespace {

constexpr i2s_port_t kPort = I2S_NUM_0;  // only I2S0 can read the ADC
constexpr int kDmaBuffers = 8;
constexpr uint32_t kTaskStackBytes = 4096;
constexpr UBaseType_t kTaskPriority = 4;  // above the loop and typing
constexpr uint16_t kAdcMax = 4095;
constexpr int32_t kFullScale = 32700;
// The DC level follows slowly (about 10 Hz), so speech is not affected.
constexpr int kCentreShift = 8;
// Start-up check: wait until Bluetooth and Wi-Fi have started, which disturbs
// the readings, then measure for two seconds.
constexpr uint32_t kSettleMs = 4000;
constexpr uint32_t kCheckMs = 2000;
// A MAX4466 powered at 3.3 V rests near the middle of the ADC range.
constexpr int kCentreLow = 1200;
constexpr int kCentreHigh = 2900;

// Loudness relative to full scale, in decibels (0 is the maximum).
float toDb(float amplitude) { return 20.0f * log10f(max(amplitude, 1.0f) / 32768.0f); }

}  // namespace

void AnalogMic::Levels::add(int32_t sample, bool isClipped) {
  squares += static_cast<int64_t>(sample) * sample;
  ++samples;
  if (isClipped) ++clipped;
  peak = max(peak, static_cast<int32_t>(abs(sample)));
}

bool AnalogMic::begin() {
  const int channel = digitalPinToAnalogChannel(settings_.pin);
  if (channel < 0 || channel >= ADC1_CHANNEL_MAX) {
    LOGF("mic", "ERROR: GPIO%u is not an ADC1 pin. Use GPIO32 to GPIO39", settings_.pin);
    return false;
  }
  buffer_ = xStreamBufferCreate(settings_.bufferBytes, 1);
  if (buffer_ == nullptr) {
    LOGF("mic", "ERROR: not enough memory for a %u byte audio buffer",
         static_cast<unsigned>(settings_.bufferBytes));
    return false;
  }

  i2s_config_t config = {};
  config.mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_RX | I2S_MODE_ADC_BUILT_IN);
  config.sample_rate = audio::kSampleRate * kOversample;
  config.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  config.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
  config.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  config.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
  config.dma_buf_count = kDmaBuffers;
  config.dma_buf_len = kBlockSamples;

  const adc1_channel_t adcChannel = static_cast<adc1_channel_t>(channel);
  if (i2s_driver_install(kPort, &config, 0, nullptr) != ESP_OK ||
      i2s_set_adc_mode(ADC_UNIT_1, adcChannel) != ESP_OK ||
      adc1_config_channel_atten(adcChannel, ADC_ATTEN_DB_12) != ESP_OK ||  // widest range
      i2s_adc_enable(kPort) != ESP_OK) {
    LOGF("mic", "ERROR: could not set up the ADC");
    return false;
  }
  if (xTaskCreatePinnedToCore(run, "mic", kTaskStackBytes, this, kTaskPriority, nullptr,
                              ARDUINO_RUNNING_CORE) != pdPASS) {
    LOGF("mic", "ERROR: could not start the capture task");
    return false;
  }
  ready_ = true;
  LOGF("mic", "capturing on GPIO%u, buffer %u ms. Stay quiet for the check",
       settings_.pin, static_cast<unsigned>(settings_.bufferBytes / audio::kBytesPerMs));
  return true;
}

bool AnalogMic::start() {
  if (!ready_) {
    LOGF("mic", "ERROR: the microphone did not start");
    return false;
  }
  recording_ = false;
  xStreamBufferReset(buffer_);
  total_ = Levels();
  second_ = Levels();
  droppedSamples_ = 0;
  replacedAtStart_ = filter_.replaced();
  ending_ = false;
  startedAt_ = millis();
  recording_ = true;
  return true;
}

void AnalogMic::endRecording() {
  if (!recording_ || ending_) return;
  endAt_ = millis() + settings_.tailMs;
  ending_ = true;
}

size_t AnalogMic::read(uint8_t *buffer, size_t maxBytes) {
  if (buffer_ == nullptr) return 0;
  const size_t wanted = min(maxBytes, settings_.chunkBytes);
  const size_t available = xStreamBufferBytesAvailable(buffer_);
  // Wait for a whole chunk, except for the last piece after release.
  if (available == 0 || (available < wanted && recording_)) return 0;
  return xStreamBufferReceive(buffer_, buffer, min(wanted, available), 0);
}

bool AnalogMic::finished() const {
  return !recording_ && (buffer_ == nullptr || xStreamBufferIsEmpty(buffer_) == pdTRUE);
}

uint32_t AnalogMic::lagMs() const {
  return buffer_ ? xStreamBufferBytesAvailable(buffer_) / audio::kBytesPerMs : 0;
}

void AnalogMic::stop() {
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
  LOGF("mic", "spike filter replaced %.1f%% of samples",
       100.0f * (filter_.replaced() - replacedAtStart_) / total_.samples);
  total_ = Levels();
}

void AnalogMic::run(void *self) { static_cast<AnalogMic *>(self)->capture(); }

void AnalogMic::capture() {
  for (;;) {
    size_t bytes = 0;
    if (i2s_read(kPort, raw_, sizeof(raw_), &bytes, portMAX_DELAY) != ESP_OK) continue;
    const size_t samples = bytes / sizeof(raw_[0]) / kOversample;
    convert(samples);
    if (!checked_) bootCheck(samples);
    if (recording_) keep(samples);
  }
}

// Turns raw ADC readings into signed 16-bit audio centred on zero.
// The ESP32 delivers 16-bit samples in swapped pairs. Averaging each pair
// makes their order irrelevant.
void AnalogMic::convert(size_t samples) {
  if (!centreKnown_ && samples > 0) {
    uint32_t sum = 0;
    for (size_t i = 0; i < samples * kOversample; ++i) sum += raw_[i] & kAdcMax;
    centre_ = static_cast<int32_t>(sum / (samples * kOversample)) << 8;
    centreKnown_ = true;
  }

  const float scale = settings_.gain * 16.0f;  // 12-bit readings to 16-bit audio
  for (size_t i = 0; i < samples; ++i) {
    int32_t sum = 0;
    for (size_t j = 0; j < kOversample; ++j) {
      // The top four bits hold the ADC channel.
      const int32_t reading = raw_[i * kOversample + j] & kAdcMax;
      if (!checked_) {
        checkLowest_ = min(checkLowest_, reading);
        checkHighest_ = max(checkHighest_, reading);
      }
      sum += reading;
    }
    const int32_t value = sum / static_cast<int32_t>(kOversample);
    centre_ += ((value << 8) - centre_) >> kCentreShift;
    const int32_t scaled = static_cast<int32_t>((value - (centre_ >> 8)) * scale);
    pcm_[i] = static_cast<int16_t>(constrain(scaled, -32768, 32767));
  }

  filter_.process(pcm_, samples);
  // Levels describe what is sent, after filtering.
  block_ = Levels();
  for (size_t i = 0; i < samples; ++i) {
    block_.add(pcm_[i], abs(static_cast<int32_t>(pcm_[i])) >= kFullScale);
  }
}

void AnalogMic::keep(size_t samples) {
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

  for (Levels *levels : {&total_, &second_}) {
    levels->squares += block_.squares;
    levels->samples += block_.samples;
    levels->clipped += block_.clipped;
    levels->peak = max(levels->peak, block_.peak);
  }
  if (second_.samples >= audio::kSampleRate) {
    const float rms = sqrtf(static_cast<float>(second_.squares) / second_.samples);
    LOGF("mic", "level: average %.0f dB, peak %.0f dB%s", toDb(rms), toDb(second_.peak),
         second_.clipped ? ", CLIPPING: turn the gain knob down" : "");
    second_ = Levels();
  }
}

// Reports once whether the wiring looks right and how fast samples arrive.
void AnalogMic::bootCheck(size_t samples) {
  const uint32_t now = millis();
  if (checkStartedAt_ == 0) checkStartedAt_ = now + kSettleMs;
  if (static_cast<int32_t>(now - checkStartedAt_) < 0) {
    checkLowest_ = kAdcMax;
    checkHighest_ = 0;
    return;
  }

  checkSamples_ += samples;
  check_.squares += block_.squares;
  check_.samples += block_.samples;
  check_.clipped += block_.clipped;
  const uint32_t elapsed = now - checkStartedAt_;
  if (elapsed < kCheckMs) return;

  checked_ = true;
  const int centre = centre_ >> 8;
  const float rms = sqrtf(static_cast<float>(check_.squares) / check_.samples);
  LOGF("mic", "check: rest level %d of %u, background %.0f dB, %lu samples per second", centre,
       kAdcMax, toDb(rms), static_cast<unsigned long>(checkSamples_ * 1000ULL / elapsed));
  LOGF("mic", "check: readings ranged from %d to %d, %lu clipped", static_cast<int>(checkLowest_),
       static_cast<int>(checkHighest_), static_cast<unsigned long>(check_.clipped));
  if (centre < kCentreLow || centre > kCentreHigh) {
    LOGF("mic", "WARNING: rest level should be near 2000. Check OUT to GPIO%u, VCC power and GND",
         settings_.pin);
  }
}
