#include "display/StatusReporter.h"

#include <WiFi.h>

#include "stt/Cleanup.h"

String StatusReporter::serverName() const {
  if (stream_.unreachable()) return "";
  return stream_.serverName().length() ? stream_.serverName() : client_.serverName();
}

// The most urgent thing to know, in at most 8 characters.
const char *StatusReporter::headline(bool serverKnown) const {
  switch (mode_.activity()) {
    case StreamMode::Activity::Listening:
      return "LISTEN";
    case StreamMode::Activity::Finishing:
      return "WAIT";
    case StreamMode::Activity::Idle:
      break;
  }
  if (typing_.busy()) return "TYPING";
  if (!wifi_.connected()) return "NO WIFI";
  if (!keyboard_.ready()) return hosts_.pairing() ? "PAIRING" : "NO HOST";
  if (!serverKnown) return "NOSERVER";
  return "READY";
}

void StatusReporter::update() {
  switch (menu_.view()) {
    case Menu::View::List:
      showLines("MENU", "BOOT: select");
      return;
    case Menu::View::Bluetooth:
      showLines("BLUETOOTH", hosts_.list().usedMask() ? "* = chosen" : "none saved");
      return;
    case Menu::View::Forget:
      showLines("FORGET WHICH?", "BOOT: select");
      return;
    case Menu::View::Confirm:
      showLines(deviceName(menu_.subject()).c_str(), "BOOT: select");
      return;
    case Menu::View::Pairing:
      showPairing();
      return;
    case Menu::View::Notice:
      showNotice();
      return;
    case Menu::View::Mode:
      showLines("MODE", "* = in use");
      return;
    case Menu::View::Cleanup:
      showLines("CLEANUP", mode_.dictation() ? "* = in use" : "dictation only");
      return;
    case Menu::View::Service:
      showLines("SERVICE", loadingServices_       ? "asking server..."
                           : services_.count() == 0 ? "no server list"
                                                    : "* = in use");
      return;
    case Menu::View::Info: {
      // The status pages, turned by hand instead of on a timer.
      DeviceStatus info = status();
      info.headline = "INFO";
      info.page = menu_.infoPage() == 0 ? DeviceStatus::Page::Connection
                                        : DeviceStatus::Page::Service;
      info.message = String(menu_.infoPage() + 1) + "/" + Menu::kInfoPages + "  BOOT: back";
      screen_.show(info);
      return;
    }
    case Menu::View::Closed:
      screen_.show(status());
      return;
  }
}

// The chosen cleanup level, else the one the server uses, else "".
String StatusReporter::cleanupInUse() const {
  if (stream_.cleanup().length() > 0) return stream_.cleanup();
  if (stream_.serverCleanup().length() > 0) return stream_.serverCleanup();
  return client_.cleanupDefault();
}

String StatusReporter::deviceName(uint8_t slot) const {
  const char *name = hosts_.list().name(slot);
  return name[0] != '\0' ? String(name) : "Device " + String(slot + 1);
}

void StatusReporter::showLines(const char *title, const char *hint) {
  String text[StatusScreen::kRows];
  text[0] = title;
  constexpr uint8_t kFirstRow = 1;
  static_assert(kFirstRow + Menu::kMaxEntries < StatusScreen::kRows, "the menu must fit");
  for (uint8_t i = 0; i < menu_.count(); ++i) {
    const Menu::Entry entry = menu_.entry(i);
    String label = Menu::itemName(entry.item);
    if (entry.item == Menu::Item::Choice) {
      const ServiceList::Service &service = services_.at(entry.slot);
      label = service.label;
      if (&service == services_.current()) label += " *";
    }
    const bool dictation = entry.item == Menu::Item::Dictation;
    if ((dictation || entry.item == Menu::Item::HoldToTalk) && dictation == mode_.dictation()) {
      label += " *";
    }
    const bool level = entry.item == Menu::Item::CleanOff ||
                       entry.item == Menu::Item::CleanLight ||
                       entry.item == Menu::Item::CleanSmart;
    if (level && cleanupInUse() == cleanup::id(entry.slot)) label += " *";
    if (entry.item == Menu::Item::Host) {
      label = deviceName(entry.slot);
      if (label.length() > 12) label.remove(12);
      if (entry.slot == hosts_.list().active()) label += " *";
    }
    text[kFirstRow + i] = String(i == menu_.selected() ? "> " : "  ") + label;
  }
  text[StatusScreen::kRows - 1] = hint;
  screen_.showText(text, kFirstRow + menu_.selected());
}

void StatusReporter::showPairing() {
  String text[StatusScreen::kRows];
  text[0] = "PAIRING";
  text[2] = "On the new one,";
  text[3] = "add Bluetooth";
  text[4] = "device " + String(bluetoothName_);
  text[6] = String(hosts_.pairingSecondsLeft()) + " s left";
  text[7] = "BOOT: cancel";
  screen_.showText(text, -1);
}

void StatusReporter::showNotice() {
  String text[StatusScreen::kRows];
  if (menu_.notice() == Menu::Notice::Full) {
    text[0] = "ALL 3 IN USE";
    text[2] = "Forget a device";
    text[3] = "first.";
  } else {
    text[0] = "NOT PAIRED";
    text[2] = "No new device";
    text[3] = "connected.";
  }
  text[7] = "BOOT: back";
  screen_.showText(text, -1);
}

DeviceStatus StatusReporter::status() const {
  DeviceStatus status;
  status.page = (millis() / config::kDisplayPageMs) % 2 == 0 ? DeviceStatus::Page::Connection
                                                             : DeviceStatus::Page::Service;
  const String server = serverName();
  status.headline = headline(server.length() > 0);
  status.wifiName = wifiName_;
  status.ipAddress = wifi_.connected() ? WiFi.localIP().toString() : String("not connected");
  status.bluetoothName = bluetoothName_;
  if (!keyboard_.accepted()) {
    // In brackets: the chosen device, not connected yet.
    const uint8_t active = hosts_.list().active();
    status.hostName = !hosts_.pairing() && hosts_.list().used(active)
                          ? "(" + deviceName(active) + ")"
                          : String("none");
  } else {
    status.hostName = keyboard_.hostName().length() ? keyboard_.hostName() : String("...");
  }
  // The last stream knows the service best: the server may have been restarted
  // with another one since the start-up check.
  const bool streamed = stream_.serviceName().length() > 0;
  const String service = streamed ? stream_.serviceName() : client_.serviceName();
  status.serviceName = service.length() ? service : String("unknown");
  String currency = streamed ? stream_.currency() : client_.currency();
  // The chosen service, once the server's list is known.
  if (const ServiceList::Service *chosen = services_.current()) {
    status.serviceName = chosen->label;
    currency = chosen->currency;
  }
  status.serverName = server.length() ? server : String("not found");
  status.cost = costs_.text(currency);
  if (typing_.failed()) {
    status.message = "typing failed";
  } else if (services_.missing() || stream_.serviceRefused()) {
    status.message = "service missing";
  } else if (stream_.modeRefused()) {
    status.message = "restart server";
  } else if (stream_.cleanupRefused()) {
    status.message = "cleanup missing";
  } else if (mode_.problem()[0] != '\0') {
    status.message = mode_.problem();
  } else if (mode_.activity() == StreamMode::Activity::Idle) {
    const String level = cleanupInUse();
    status.message = !mode_.dictation()  ? String("hold to talk")
                     : level.length() == 0 ? String("press to dictate")
                                           : "dictate: " + level;
  } else if (mode_.dictation() && mode_.activity() == StreamMode::Activity::Listening) {
    const uint32_t seconds = mode_.recordingSeconds();
    status.message = String("press: stop ") + (seconds / 60) + ":" +
                     (seconds % 60 < 10 ? "0" : "") + (seconds % 60);
  }
  return status;
}
