// Product and behaviour settings. Rename the product here and nowhere else.
#pragma once

#include <stddef.h>
#include <stdint.h>

#define PRODUCT_NAME "Kehkey"

// Which microphone is wired: 0 for the analog MAX4466, 1 for the digital
// INMP441 (I2S). Their pins are in board_pins.h.
#ifndef MIC_IS_DIGITAL
#define MIC_IS_DIGITAL 1
#endif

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

// Dictation only: let the server send new lines (for lists). They are typed as
// Shift+Enter, which starts a new line without sending a chat message. Plain
// Enter (false below) can send a message or run a command. In a terminal even
// Shift+Enter may run the line.
constexpr bool kTypeNewLines = true;
constexpr bool kNewLineWithShift = true;

// Status display (SSD1306-compatible OLED). The firmware runs without one.
constexpr bool kDisplayEnabled = true;
constexpr bool kDisplayRotate180 = true;  // how the display is mounted
constexpr uint32_t kDisplayRefreshMs = 250;
constexpr uint32_t kDisplayPageMs = 5000;  // how long each of the two screens shows

// Saved Bluetooth devices.
constexpr uint32_t kPairingTimeoutMs = 120000;     // pairing mode from the menu
constexpr uint32_t kBleSecurityTimeoutMs = 30000;  // to finish pairing once connected

// Menu (needs the display).
constexpr uint32_t kLongPressMs = 800;       // holding the menu button goes back
constexpr uint32_t kMenuTimeoutMs = 15000;   // closes without input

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
// Analog mic: software gain (prefer the knob on the module).
constexpr float kAnalogMicGain = 1.0f;
// Analog mic: removes radio spikes (see audio/SpikeFilter.h). A factor of 0
// turns it off.
constexpr float kMicSpikeFactor = 3.0f;
constexpr int kMicSpikeFloor = 2500;  // out of 32768
// Digital mic: multiplies its signal, which is quiet for normal speech. Lower
// it if the log reports clipping; raise it if levels stay below about -35 dB
// while speaking.
constexpr float kDigitalMicGain = 8.0f;
constexpr uint32_t kMicTailMs = 200;           // recorded after release

// Dictation mode (press to start, press to stop) stops by itself after this, so
// a forgotten recording does not run, and cost, for ever.
constexpr uint32_t kMaxDictationMs = 180000;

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
// The start-up check and the service list are small and quick.
constexpr uint16_t kHttpInfoTimeoutMs = 5000;
// Larger server replies are refused to protect memory.
constexpr int kMaxReplyBytes = 8192;

}  // namespace config
