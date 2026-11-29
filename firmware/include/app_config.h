// Product and behaviour settings. Rename the product here and nowhere else.
#pragma once

#include <stddef.h>
#include <stdint.h>

#define PRODUCT_NAME "Kehkey"

namespace config {

// BLE identity shown on the paired device.
constexpr const char *kBleDeviceName = PRODUCT_NAME;
constexpr const char *kBleManufacturer = PRODUCT_NAME;

constexpr uint32_t kSerialBaud = 115200;
constexpr uint32_t kButtonDebounceMs = 30;

// Time between keyboard reports. It follows the Bluetooth connection interval,
// within these limits. Raise both if characters get lost.
constexpr uint32_t kMinKeyGapMs = 8;
constexpr uint32_t kMaxKeyGapMs = 20;
// Extra pause after each space. Apps that check spelling at the end of a word
// can drop the keys that follow immediately. 0 turns it off.
constexpr uint32_t kPauseAfterSpaceMs = 50;

// Status display (SSD1306-compatible OLED). The firmware runs without one.
constexpr bool kDisplayEnabled = true;
constexpr bool kDisplayRotate180 = true;  // how the display is mounted
constexpr uint32_t kDisplayRefreshMs = 250;

// How often free memory is logged while idle.
constexpr uint32_t kHeapLogIntervalMs = 30000;

// What the button does.
enum class Mode {
  Microphone,  // phase 4: hold to talk, audio is streamed while held
  StreamFile,  // phase 3: press and release streams kStreamFilePath
  UploadFile,  // phase 2: press and release uploads kUploadFilePath
};
constexpr Mode kMode = Mode::Microphone;

// Microphone.
constexpr size_t kMicBufferBytes = 64 * 1024;  // about 2 s, for network stalls
constexpr float kMicGain = 1.0f;               // prefer the knob on the module
constexpr uint32_t kMicTailMs = 200;           // recorded after release
// Removes radio spikes from the analog mic (see audio/SpikeFilter.h). Set the
// factor to 0 to turn it off, for example with a digital mic.
constexpr float kMicSpikeFactor = 3.0f;
constexpr int kMicSpikeFloor = 2500;           // out of 32768

// Phase 3: the recording that is streamed at real-time speed.
constexpr const char *kStreamFilePath = "/sample.wav";
constexpr size_t kStreamChunkBytes = 2048;  // 64 ms of audio
constexpr uint32_t kStreamConnectTimeoutMs = 8000;
constexpr uint32_t kStreamReplyTimeoutMs = 30000;
// Phrases that may wait to be typed.
constexpr size_t kTypingQueueLength = 16;

// Phase 2: the recording in LittleFS that is uploaded on each button release.
constexpr const char *kUploadFilePath = "/sample.mp3";
constexpr const char *kUploadContentType = "audio/mpeg";

// Typed after each transcript so the next one does not run into it.
constexpr bool kAddTrailingSpace = true;

constexpr uint32_t kWifiRetryMs = 15000;
constexpr uint16_t kHttpConnectTimeoutMs = 5000;
constexpr uint16_t kHttpReplyTimeoutMs = 30000;
// Larger server replies are refused to protect memory.
constexpr int kMaxReplyBytes = 8192;

}  // namespace config
