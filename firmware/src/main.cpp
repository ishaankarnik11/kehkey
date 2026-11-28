// Wiring only: modules are created here and connected to each other.
#include <Arduino.h>

#include "app_config.h"
#include "audio/LittleFsAudioFile.h"
#include "audio/WavFileSource.h"
#include "board_pins.h"
#include "diag/Log.h"
#include "input/Button.h"
#include "modes/FileUploadMode.h"
#include "modes/StreamMode.h"
#include "net/WifiLink.h"
#include "output/BleKeyboardOutput.h"
#include "output/TypingQueue.h"
#include "secrets_config.h"
#include "stt/SttClient.h"
#include "stt/SttStream.h"

namespace {

Button button(pins::kButton, config::kButtonDebounceMs);
BleKeyboardOutput keyboard(config::kMinKeyGapMs, config::kMaxKeyGapMs,
                           config::kPauseAfterSpaceMs);
WifiLink wifi(WIFI_SSID, WIFI_PASSWORD, config::kWifiRetryMs);
SttClient stt(SERVER_URL, SERVER_TOKEN, config::kHttpConnectTimeoutMs,
              config::kHttpReplyTimeoutMs, config::kMaxReplyBytes);

// Streaming (config::kStreamAudio).
WavFileSource wavSource(config::kStreamFilePath);
TypingQueue typingQueue(keyboard, config::kTypingQueueLength);
SttStream sttStream(SERVER_URL, SERVER_TOKEN, config::kStreamConnectTimeoutMs,
                    config::kStreamReplyTimeoutMs);
StreamMode streamMode(wifi, sttStream, wavSource, typingQueue, config::kAddTrailingSpace);

// Whole-file upload.
LittleFsAudioFile recording(config::kUploadFilePath, config::kUploadContentType);
FileUploadMode uploadMode(wifi, stt, recording, keyboard, config::kAddTrailingSpace);

uint32_t lastHeapLog = 0;

}  // namespace

void setup() {
  Serial.begin(config::kSerialBaud);
  delay(300);
  Serial.println();
  LOGF("main", "%s firmware, built %s %s", PRODUCT_NAME, __DATE__, __TIME__);
  LOGF("main", "chip %s rev %d, %d core(s), flash %u KB, PSRAM %u KB", ESP.getChipModel(),
       ESP.getChipRevision(), ESP.getChipCores(),
       static_cast<unsigned>(ESP.getFlashChipSize() / 1024),
       static_cast<unsigned>(ESP.getPsramSize() / 1024));
  logHeap("boot");

  button.begin();
  if (config::kStreamAudio) {
    LOGF("main", "mode: stream a recording");
    wavSource.begin();
    if (!typingQueue.begin()) LOGF("main", "ERROR: could not start the typing task");
    streamMode.begin();
  } else {
    LOGF("main", "mode: upload a recording");
    recording.begin();
  }

  if (keyboard.begin(config::kBleDeviceName, config::kBleManufacturer)) {
    LOGF("ble", "advertising as \"%s\"", config::kBleDeviceName);
  } else {
    LOGF("ble", "ERROR: Bluetooth did not start");
  }
  logHeap("BLE started");

  if (config::secretsFilledIn()) {
    wifi.begin();
    logHeap("Wi-Fi started");
  } else {
    LOGF("wifi", "ERROR: not configured. Fill in include/secrets.h and upload again");
  }
}

void loop() {
  if (wifi.poll()) {
    logHeap("Wi-Fi connected");
    stt.checkServer();
    logHeap("after server check");
  }

  const ButtonEvent event = button.poll();
  if (config::kStreamAudio) {
    streamMode.handle(event);
    streamMode.poll();
  } else {
    uploadMode.handle(event);
  }

  if (millis() - lastHeapLog >= config::kHeapLogIntervalMs) {
    lastHeapLog = millis();
    LOGF("status", "keyboard: %s, Wi-Fi: %s", keyboard.status(),
         wifi.connected() ? "connected" : "not connected");
    logHeap("idle");
  }
  delay(streamMode.busy() ? 2 : 5);
}
