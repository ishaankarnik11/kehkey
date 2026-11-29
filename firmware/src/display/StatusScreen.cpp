#include "display/StatusScreen.h"

#include <Wire.h>

#include "diag/Log.h"

namespace {

constexpr uint8_t kAddresses[] = {0x3C, 0x3D};
constexpr uint32_t kPowerOnWaitMs = 1500;
constexpr uint32_t kRetryMs = 5000;

// The font holds plain ASCII only. Phone names often contain a curly
// apostrophe (UTF-8 E2 80 99); other characters become "?".
String printable(const String &text) {
  String out;
  for (size_t i = 0; i < text.length(); ++i) {
    const uint8_t c = text[i];
    if (c >= 0x20 && c < 0x7F) {
      out += static_cast<char>(c);
    } else if (c == 0xE2 && i + 2 < text.length() && static_cast<uint8_t>(text[i + 1]) == 0x80 &&
               static_cast<uint8_t>(text[i + 2]) == 0x99) {
      out += '\'';
      i += 2;
    } else if (c >= 0xC0) {  // the first byte of another multi-byte character
      out += '?';
    }
  }
  return out;
}

String fitted(const String &text, uint8_t width) {
  String out = printable(text);
  if (out.length() > width) out.remove(width);
  while (out.length() < width) out += ' ';  // overwrite what was there
  return out;
}

}  // namespace

bool StatusScreen::begin() {
  Wire.begin(sdaPin_, sclPin_);
  const uint32_t since = millis();
  do {
    if (connect()) return true;
    delay(50);
  } while (millis() - since < kPowerOnWaitMs);
  LOGF("screen", "not found. Check SDA to GPIO%u, SCL to GPIO%u, VCC to 3V3 and GND", sdaPin_,
       sclPin_);
  diagnose();
  triedAt_ = millis();
  return false;
}

void StatusScreen::retry() {
  if (present_ || millis() - triedAt_ < kRetryMs) return;
  triedAt_ = millis();
  connect();
}

bool StatusScreen::connect() {
  for (const uint8_t address : kAddresses) {
    Wire.beginTransmission(address);
    if (Wire.endTransmission() != 0) continue;
    screen_.setI2CAddress(address << 1);
    screen_.begin();
    screen_.setFlipMode(rotate180_ ? 1 : 0);
    screen_.setFont(u8x8_font_chroma48medium8_r);
    screen_.clear();
    present_ = true;
    LOGF("screen", "found at address 0x%02X (SDA GPIO%u, SCL GPIO%u)", address, sdaPin_, sclPin_);
    return true;
  }
  return false;
}

void StatusScreen::diagnose() {
  Wire.end();
  // A powered module pulls both lines up, more strongly than the weak
  // pull-down used here.
  const uint8_t lines[] = {sdaPin_, sclPin_};
  const char *const names[] = {"SDA", "SCL"};
  for (int i = 0; i < 2; ++i) {
    pinMode(lines[i], INPUT_PULLDOWN);
    delay(5);
    const bool pulledUp = digitalRead(lines[i]) == HIGH;
    LOGF("screen", "%s GPIO%u: %s", names[i], lines[i],
         pulledUp ? "reaches a powered module"
                  : "nothing there (loose wire, wrong pin, or display without power)");
    pinMode(lines[i], INPUT);
  }
  // Does anything answer, on these pins or with the two wires swapped?
  for (const bool swapped : {false, true}) {
    Wire.begin(swapped ? sclPin_ : sdaPin_, swapped ? sdaPin_ : sclPin_);
    for (uint8_t address = 8; address < 120; ++address) {
      Wire.beginTransmission(address);
      if (Wire.endTransmission() != 0) continue;
      LOGF("screen", "a device answers at 0x%02X%s", address,
           swapped ? " with SDA and SCL SWAPPED" : "");
      break;
    }
    Wire.end();
  }
  Wire.begin(sdaPin_, sclPin_);  // ready for retry()
}

void StatusScreen::use(Layout layout) {
  if (layout == layout_) return;
  layout_ = layout;
  screen_.clear();
  headline_ = "";
  for (String &shown : lines_) shown = "";
}

void StatusScreen::showText(const String (&text)[kRows], int highlighted) {
  if (!present_) return;
  use(Layout::Text);
  for (uint8_t row = 0; row < kRows; ++row) line(row, text[row], row == highlighted);
}

void StatusScreen::show(const DeviceStatus &status) {
  if (!present_) return;
  use(Layout::Status);

  const String headline = fitted(status.headline, kColumns / 2);
  if (headline != headline_) {
    headline_ = headline;
    screen_.draw2x2String(0, 0, headline_.c_str());
  }
  if (status.page == DeviceStatus::Page::Connection) {
    line(2, "WiFi " + status.wifiName);
    line(3, " " + status.ipAddress);
    line(4, "BT   " + status.bluetoothName);
    line(5, "Host " + status.hostName);
    line(6, "");
  } else {
    line(2, "STT  " + status.serviceName);
    line(3, "PC   " + status.serverName);
    line(4, "");
    line(5, "Cost since start");
    line(6, " " + status.cost);
  }
  line(7, status.message);
}

void StatusScreen::line(uint8_t row, const String &text, bool inverse) {
  const String next = fitted(text, kColumns);
  const String key = String(inverse ? '*' : ' ') + next;
  if (key == lines_[row]) return;
  lines_[row] = key;
  screen_.setInverseFont(inverse ? 1 : 0);
  screen_.drawString(0, row, next.c_str());
  screen_.setInverseFont(0);
}
