// A 128x64 SSD1306-compatible OLED on I2C, used as 8 lines of 16 characters.
// Text goes straight to the display, so no screen buffer is held in memory.
#pragma once

#include <Arduino.h>
#include <U8x8lib.h>

// Everything the screen shows.
struct DeviceStatus {
  const char *headline = "";  // large, up to 8 characters
  String wifiName;
  String ipAddress;
  String bluetoothName;
  String hostName;    // the paired device
  String serverName;  // the computer transcribing
  String message;
};

class StatusScreen {
 public:
  StatusScreen(uint8_t sdaPin, uint8_t sclPin, bool rotate180)
      : sdaPin_(sdaPin),
        sclPin_(sclPin),
        rotate180_(rotate180),
        screen_(U8X8_PIN_NONE, sclPin, sdaPin) {}

  // Returns false, and stays silent afterwards, if no display answers.
  bool begin();
  // Redraws only the lines that changed.
  void show(const DeviceStatus &status);

 private:
  static constexpr uint8_t kRows = 8;
  static constexpr uint8_t kColumns = 16;

  void line(uint8_t row, const String &text);

  const uint8_t sdaPin_;
  const uint8_t sclPin_;
  const bool rotate180_;
  U8X8_SSD1306_128X64_NONAME_HW_I2C screen_;
  bool present_ = false;
  String headline_;
  String lines_[kRows];
};
