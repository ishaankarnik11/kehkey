// Debounced push button, active low.
#pragma once

#include <Arduino.h>

enum class ButtonEvent { None, Pressed, Released };

class Button {
 public:
  Button(uint8_t pin, uint32_t debounceMs) : pin_(pin), debounceMs_(debounceMs) {}

  void begin();
  // Call often. Returns each press and release once.
  ButtonEvent poll();

 private:
  const uint8_t pin_;
  const uint32_t debounceMs_;
  bool stableDown_ = false;
  bool lastReadingDown_ = false;
  uint32_t changedAt_ = 0;
};
