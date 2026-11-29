#include "display/StatusScreen.h"

#include <Wire.h>

#include "diag/Log.h"

namespace {

constexpr uint8_t kAddresses[] = {0x3C, 0x3D};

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
  LOGF("screen", "not found. Check SDA to GPIO%u, SCL to GPIO%u, VCC to 3V3 and GND", sdaPin_,
       sclPin_);
  return false;
}

void StatusScreen::show(const DeviceStatus &status) {
  if (!present_) return;

  const String headline = fitted(status.headline, kColumns / 2);
  if (headline != headline_) {
    headline_ = headline;
    screen_.draw2x2String(0, 0, headline_.c_str());
  }
  line(2, "WiFi " + status.wifiName);
  line(3, " " + status.ipAddress);
  line(4, "BT   " + status.bluetoothName);
  line(5, "Host " + status.hostName);
  line(6, "STT  " + status.serverName);
  line(7, status.message);
}

void StatusScreen::line(uint8_t row, const String &text) {
  const String next = fitted(text, kColumns);
  if (next == lines_[row]) return;
  lines_[row] = next;
  screen_.drawString(0, row, next.c_str());
}
