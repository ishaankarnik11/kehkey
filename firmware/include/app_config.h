// Product and behaviour settings. Rename the product here and nowhere else.
#pragma once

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

// How often free memory is logged while idle.
constexpr uint32_t kHeapLogIntervalMs = 30000;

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
