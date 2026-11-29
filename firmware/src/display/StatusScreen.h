// A 128x64 SSD1306-compatible OLED on I2C, used as 8 lines of 16 characters.
// Text goes straight to the display, so no screen buffer is held in memory.
#pragma once

#include <Arduino.h>
#include <U8x8lib.h>

// Everything the screen shows. The headline and message are always visible;
// the lines between them are spread over two pages.
struct DeviceStatus {
  enum class Page { Connection, Service };

  Page page = Page::Connection;
  const char *headline = "";  // large, up to 8 characters
  // Connection page.
  String wifiName;
  String ipAddress;
  String bluetoothName;
  String hostName;  // the paired device
  // Service page.
  String serviceName;  // the speech-to-text service
  String serverName;   // the computer running the server
  String cost;         // since start, ready to show
  // Both pages.
  String message;
};

class StatusScreen {
 public:
  StatusScreen(uint8_t sdaPin, uint8_t sclPin, bool rotate180)
      : sdaPin_(sdaPin),
        sclPin_(sclPin),
        rotate180_(rotate180),
        screen_(U8X8_PIN_NONE, sclPin, sdaPin) {}

  static constexpr uint8_t kRows = 8;
  static constexpr uint8_t kColumns = 16;

  // Waits a moment for the display, which wakes up later than the board after
  // power-on. Returns false if none answers.
  bool begin();
  // Looks again, now and then, for a display that has not answered. Takes
  // about 1.5 s when it finds one.
  void retry();
  bool present() const { return present_; }
  // The status screen. Redraws only the lines that changed.
  void show(const DeviceStatus &status);
  // Eight lines of text, one of them highlighted (-1 for none).
  void showText(const String (&text)[kRows], int highlighted);

 private:
  enum class Layout { Blank, Status, Text };

  // Sets the display up if it answers.
  bool connect();
  // Logs why no display might be answering.
  void diagnose();
  // Clears the screen when changing between layouts.
  void use(Layout layout);
  void line(uint8_t row, const String &text, bool inverse = false);

  const uint8_t sdaPin_;
  const uint8_t sclPin_;
  const bool rotate180_;
  U8X8_SSD1306_128X64_NONAME_HW_I2C screen_;
  bool present_ = false;
  uint32_t triedAt_ = 0;
  Layout layout_ = Layout::Blank;
  String headline_;
  String lines_[kRows];  // what is on screen, with a mark for highlighted lines
};
