// Wiring only: modules are created here and connected to each other.
#include <Arduino.h>

#include "app_config.h"
#include "audio/LittleFsAudioFile.h"
#include "audio/WavFileSource.h"
#include "ble/HostManager.h"
#include "board_pins.h"
#include "diag/Log.h"
#include "display/StatusReporter.h"
#include "display/StatusScreen.h"
#include "input/Button.h"
#include "input/PressGesture.h"
#include "menu/Menu.h"
#include "modes/FileUploadMode.h"
#include "modes/ModeStore.h"
#include "modes/StreamMode.h"
#include "net/WifiLink.h"
#include "output/BleKeyboardOutput.h"
#include "output/TypingQueue.h"
#include "secrets_config.h"
#include "stt/Cleanup.h"
#include "stt/CleanupStore.h"
#include "stt/CostMeter.h"
#include "stt/ServiceList.h"
#include "stt/ServiceStore.h"
#include "stt/SttClient.h"
#include "stt/SttStream.h"
#if MIC_IS_DIGITAL
#include "audio/I2sMic.h"
#else
#include "audio/AnalogMic.h"
#endif

namespace {

Button button(pins::kButton, config::kButtonDebounceMs);
BleKeyboardOutput keyboard(config::kMinKeyGapMs, config::kMaxKeyGapMs,
                           config::kPauseAfterSpaceMs);
HostManager hosts(keyboard, config::kPairingTimeoutMs, config::kBleSecurityTimeoutMs);
WifiLink wifi(WIFI_SSID, WIFI_PASSWORD, config::kWifiRetryMs);
SttClient stt(SERVER_URL, SERVER_TOKEN, config::kHttpConnectTimeoutMs,
              config::kHttpReplyTimeoutMs, config::kHttpInfoTimeoutMs, config::kMaxReplyBytes);
// Speech-to-text services: the server's list and the one chosen here.
ServiceList services;

constexpr bool kUsesMic = config::kMode == config::Mode::Microphone;
constexpr bool kStreams = config::kMode != config::Mode::UploadFile;

// Streaming, from the microphone or a stored recording.
#if MIC_IS_DIGITAL
I2sMic mic({pins::kMicSck, pins::kMicWs, pins::kMicSd, config::kMicBufferBytes,
            config::kStreamChunkBytes, config::kDigitalMicGain, config::kMicTailMs});
#else
AnalogMic mic({pins::kMicOut, config::kMicBufferBytes, config::kStreamChunkBytes,
               config::kAnalogMicGain, config::kMicTailMs, config::kMicSpikeFactor,
               config::kMicSpikeFloor});
#endif
WavFileSource wavSource(config::kStreamFilePath);
PcmSource &streamSource = kUsesMic ? static_cast<PcmSource &>(mic) : wavSource;
TypingQueue typingQueue(keyboard, config::kTypingQueueLength);
SttStream sttStream(SERVER_URL, SERVER_TOKEN, config::kStreamConnectTimeoutMs,
                    config::kStreamReplyTimeoutMs);
StreamMode streamMode(wifi, sttStream, streamSource, typingQueue, config::kAddTrailingSpace,
                      kUsesMic);

// Whole-file upload.
LittleFsAudioFile recording(config::kUploadFilePath, config::kUploadContentType);
FileUploadMode uploadMode(wifi, stt, recording, keyboard, config::kAddTrailingSpace);

// Status screen.
CostMeter costs;
StatusScreen screen(pins::kOledSda, pins::kOledScl, config::kDisplayRotate180);

// Menu.
Button menuButton(pins::kMenuButton, config::kButtonDebounceMs);
PressGesture menuPress(config::kLongPressMs);
Menu menu(config::kMenuTimeoutMs);

StatusReporter reporter(screen, wifi, keyboard, stt, sttStream, streamMode, typingQueue, costs,
                        menu, hosts, services, WIFI_SSID, config::kBleDeviceName);

uint32_t lastHeapLog = 0;
uint32_t lastScreenUpdate = 0;
bool bleStarted = false;
bool fetchServices = false;  // the Service menu has just opened

static_assert(ServiceList::kMax == Menu::kMaxServices, "the menu must show every service");

void useChosenService() {
  stt.useService(services.chosenId());
  sttStream.useService(services.chosenId());
}

// Carries out what was chosen in the menu.
void apply(const Menu::Action &action) {
  switch (action.type) {
    case Menu::Action::Type::SwitchHost:
      hosts.switchTo(action.slot);
      break;
    case Menu::Action::Type::StartPairing:
      if (!hosts.startPairing()) menu.pairingEnded(false, millis());
      break;
    case Menu::Action::Type::CancelPairing:
      hosts.cancelPairing();
      break;
    case Menu::Action::Type::ForgetHost:
      hosts.forget(action.slot);
      break;
    case Menu::Action::Type::OpenService:
      fetchServices = true;  // after the screen shows that it is asking
      reporter.setLoadingServices(wifi.connected());
      break;
    case Menu::Action::Type::ChooseMode:
      streamMode.setDictation(action.slot == 1);
      mode_store::saveDictation(streamMode.dictation());
      LOGF("mode", "chose %s", streamMode.dictation() ? "dictation" : "hold to talk");
      break;
    case Menu::Action::Type::ChooseCleanup:
      cleanup_store::save(action.slot);
      sttStream.useCleanup(cleanup::id(action.slot));
      LOGF("cleanup", "chose %s", cleanup::id(action.slot));
      break;
    case Menu::Action::Type::ChooseService:
      if (action.slot >= services.count()) break;
      services.choose(services.at(action.slot).id);
      service_store::save(services.chosenId());
      useChosenService();
      sttStream.forgetService();
      LOGF("service", "chose %s", services.chosenId());
      break;
    case Menu::Action::Type::None:
      break;
  }
}

// Runs the menu from its button. Returns true while the talk button belongs to
// the menu.
bool handleMenu(ButtonEvent talk) {
  const uint32_t now = millis();
  const PressGesture::Result press = menuPress.update(menuButton.poll(), now);
  const bool wasOpen = menu.open();
  menu.setHosts(hosts.list().usedMask());
  menu.setServices(services.count());

  if (press == PressGesture::Result::Long) {
    apply(menu.back(now));
  } else if (press == PressGesture::Result::Short) {
    if (!wasOpen && (!screen.present() || streamMode.busy() || typingQueue.busy())) {
      LOGF("menu", "not opened: %s", screen.present() ? "still recording or typing" : "no display");
    } else {
      apply(menu.select(now));
    }
  }
  if (menu.open() && talk == ButtonEvent::Pressed) menu.next(now);
  bool paired;
  if (hosts.takePairingResult(paired)) menu.pairingEnded(paired, now);
  menu.setHosts(hosts.list().usedMask());
  menu.poll(now);

  if (menu.takeChange()) {
    if (menu.open() != wasOpen) LOGF("menu", "%s", menu.open() ? "opened" : "closed");
    lastScreenUpdate = now - config::kDisplayRefreshMs;  // redraw at once
  }
  // A release that follows the menu closing is ignored by the modes, because
  // they never saw the press.
  return wasOpen || menu.open();
}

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

  const auto countCost = [](const char *currency, double amount) { costs.add(currency, amount); };
  sttStream.onUsage(countCost);
  stt.onUsage(countCost);

  services.choose(service_store::load().c_str());
  useChosenService();
  LOGF("service", "chosen: %s",
       services.chosenId()[0] != '\0' ? services.chosenId() : "the server's default");

  sttStream.useCleanup(cleanup::id(cleanup_store::load()));
  LOGF("cleanup", "chosen: %s",
       sttStream.cleanup().length() ? sttStream.cleanup().c_str() : "the server's default");

  button.begin();
  menuButton.begin();
  // A button that reads pressed before anyone touches it is wired wrongly.
  LOGF("button", "on GPIO%u, %s", pins::kButton,
       digitalRead(pins::kButton) == LOW ? "reads PRESSED: check the wiring" : "released");
  if (config::kDisplayEnabled && screen.begin()) {
    DeviceStatus starting;
    starting.headline = "STARTING";
    starting.bluetoothName = config::kBleDeviceName;
    screen.show(starting);
    logHeap("screen started");
  }
  if (kStreams) {
    LOGF("main", "mode: %s", kUsesMic ? "hold to talk" : "stream a recording");
    // Before Bluetooth and Wi-Fi, while a large block of memory is still free.
    if (kUsesMic) {
      mic.begin();
      logHeap("microphone started");
    } else {
      wavSource.begin();
    }
    if (!typingQueue.begin()) LOGF("main", "ERROR: could not start the typing task");
    streamMode.begin();
    streamMode.setDictation(mode_store::loadDictation());
    LOGF("mode", "talk mode: %s", streamMode.dictation() ? "dictation" : "hold to talk");
  } else {
    LOGF("main", "mode: upload a recording");
    recording.begin();
  }

  if (keyboard.begin(config::kBleDeviceName, config::kBleManufacturer)) {
    LOGF("ble", "started as \"%s\"", config::kBleDeviceName);
    hosts.begin();
    bleStarted = true;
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
    stt.checkServer(services);
    logHeap("after server check");
  }

  if (bleStarted) hosts.poll();

  ButtonEvent event = button.poll();
  if (handleMenu(event)) event = ButtonEvent::None;
  if (kStreams) {
    streamMode.handle(event);
    streamMode.poll();
  } else {
    uploadMode.handle(event);
  }

  // Reading the host's name blocks briefly, so never during a recording.
  if (!streamMode.busy()) keyboard.pollHostName();

  if (config::kDisplayEnabled && !streamMode.busy()) screen.retry();

  if (config::kDisplayEnabled && millis() - lastScreenUpdate >= config::kDisplayRefreshMs) {
    lastScreenUpdate = millis();
    reporter.update();
  }

  // Takes up to a few seconds if the server does not answer.
  if (fetchServices) {
    fetchServices = false;
    reporter.update();
    if (wifi.connected()) stt.checkServer(services);
    reporter.setLoadingServices(false);
    menu.setServices(services.count());
    lastScreenUpdate = millis() - config::kDisplayRefreshMs;
  }

  if (millis() - lastHeapLog >= config::kHeapLogIntervalMs) {
    lastHeapLog = millis();
    LOGF("status", "keyboard: %s, Wi-Fi: %s", keyboard.status(),
         wifi.connected() ? "connected" : "not connected");
    logHeap("idle");
  }
  delay(streamMode.busy() ? 2 : 5);
}
