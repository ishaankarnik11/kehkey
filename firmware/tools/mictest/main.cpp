// Standalone INMP441 test: nothing but the microphone and the serial log.
//
//   pio run -e mictest -t upload
//
// It tries several I2S settings in turn, forever. The first is the one from
// https://randomnerdtutorials.com/esp32-inmp441-i2s-microphone-arduino/ with
// this board's pins. A working mic shows a "noise" figure in the tens or more
// even in a quiet room, and a much larger one while someone speaks.
//
// Upload the normal firmware again afterwards (pio run -t upload).
#include <Arduino.h>
#include <driver/i2s.h>
#include <math.h>

#include "../../include/board_pins.h"

namespace {

constexpr i2s_port_t kPort = I2S_NUM_0;
constexpr size_t kWords = 512;
// The mic's output takes a few seconds to settle after its clock starts.
constexpr uint32_t kSettleMs = 5000;
constexpr uint32_t kMeasureMs = 6000;

struct Setup {
  const char *name;
  i2s_channel_fmt_t channels;
  i2s_comm_format_t format;
};

const Setup kSetups[] = {
    {"A: published example (left only, I2S format)", I2S_CHANNEL_FMT_ONLY_LEFT,
     I2S_COMM_FORMAT_STAND_I2S},
    {"B: right only, I2S format", I2S_CHANNEL_FMT_ONLY_RIGHT, I2S_COMM_FORMAT_STAND_I2S},
    {"C: left only, MSB format", I2S_CHANNEL_FMT_ONLY_LEFT, I2S_COMM_FORMAT_STAND_MSB},
    {"D: right only, MSB format", I2S_CHANNEL_FMT_ONLY_RIGHT, I2S_COMM_FORMAT_STAND_MSB},
};

int32_t words[kWords];

bool install(const Setup &setup) {
  i2s_config_t config = {};
  config.mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_RX);
  config.sample_rate = 16000;
  config.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  config.channel_format = setup.channels;
  config.communication_format = setup.format;
  config.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
  config.dma_buf_count = 8;
  config.dma_buf_len = kWords;
  config.use_apll = false;

  i2s_pin_config_t wiring = {};
  wiring.mck_io_num = I2S_PIN_NO_CHANGE;
  wiring.bck_io_num = pins::kMicSck;
  wiring.ws_io_num = pins::kMicWs;
  wiring.data_out_num = I2S_PIN_NO_CHANGE;
  wiring.data_in_num = pins::kMicSd;

  if (i2s_driver_install(kPort, &config, 0, nullptr) != ESP_OK) return false;
  if (i2s_set_pin(kPort, &wiring) != ESP_OK) return false;
  i2s_zero_dma_buffer(kPort);
  return true;
}

// Reads for `durationMs`, optionally printing figures every half second.
void run(uint32_t durationMs, bool report) {
  const uint32_t startedAt = millis();
  uint32_t windowAt = startedAt;
  double sum = 0, squares = 0;
  int32_t lowest = INT32_MAX, highest = INT32_MIN;
  uint32_t count = 0;
  while (millis() - startedAt < durationMs) {
    size_t bytes = 0;
    if (i2s_read(kPort, words, sizeof(words), &bytes, pdMS_TO_TICKS(200)) != ESP_OK) continue;
    const size_t n = bytes / sizeof(words[0]);
    for (size_t i = 0; i < n; ++i) {
      const int32_t value = words[i] >> 8;  // 24 bits, in the top of the word
      sum += value;
      squares += static_cast<double>(value) * value;
      lowest = min(lowest, value);
      highest = max(highest, value);
    }
    count += n;
    if (millis() - windowAt < 500 || count == 0) continue;
    if (report) {
      const double mean = sum / count;
      const double noise = sqrt(max(squares / count - mean * mean, 0.0));
      Serial.printf("  noise %9.0f   range %8ld to %8ld   words %08lX %08lX %08lX\n", noise,
                    static_cast<long>(lowest), static_cast<long>(highest),
                    static_cast<unsigned long>(words[0]), static_cast<unsigned long>(words[1]),
                    static_cast<unsigned long>(words[2]));
    }
    sum = squares = 0;
    count = 0;
    lowest = INT32_MAX;
    highest = INT32_MIN;
    windowAt = millis();
  }
}

}  // namespace

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.printf("\nMIC TEST: SCK GPIO%u, WS GPIO%u, SD GPIO%u, L/R to GND, VDD 3V3\n", pins::kMicSck,
                pins::kMicWs, pins::kMicSd);
}

void loop() {
  for (const Setup &setup : kSetups) {
    Serial.printf("\n=== %s ===\n", setup.name);
    if (!install(setup)) {
      Serial.println("  could not set up I2S");
      i2s_driver_uninstall(kPort);
      continue;
    }
    Serial.println("  settling, 5 s...");
    run(kSettleMs, false);
    Serial.println("  >>> SPEAK or CLAP near the mic now, for 6 s <<<");
    run(kMeasureMs, true);
    i2s_driver_uninstall(kPort);
  }
}
