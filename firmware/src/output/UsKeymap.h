// ASCII to USB HID key codes for the US keyboard layout.
#pragma once

#include <stdint.h>

struct KeyStroke {
  uint8_t usage;  // HID usage ID, 0 means "cannot be typed"
  bool shift;
};

KeyStroke usKeyStroke(char c);
