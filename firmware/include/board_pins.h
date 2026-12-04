// Every board pin lives here.
#pragma once

#include <stdint.h>

namespace pins {

// The talk button: wired between this pin and GND, active low, using the
// internal pull-up. Do not use a strapping pin (GPIO0, 2, 5, 12 or 15).
// While the menu is open it moves to the next item instead of recording.
constexpr uint8_t kButton = 27;

// The menu button: opens the menu, selects, and (held) goes back. This is the
// onboard BOOT button, read like any button once the board is running. Holding
// it during reset still enters the bootloader.
constexpr uint8_t kMenuButton = 0;

// OLED display on I2C.
constexpr uint8_t kOledSda = 32;
constexpr uint8_t kOledScl = 13;

// MAX4466 analog microphone output (MIC_IS_DIGITAL 0). Must be an ADC1 pin
// (GPIO32 to GPIO39): the other ADC cannot be used while Wi-Fi is on. VCC goes
// to 3V3 (never VIN, 5 V) and GND to GND. See docs/wiring-current.png.
constexpr uint8_t kMicOut = 34;

// INMP441 digital microphone (MIC_IS_DIGITAL 1). L/R goes to GND, VDD to 3V3 (never VIN, 5 V).
// See docs/wiring-inmp441.png.
constexpr uint8_t kMicSck = 26;
constexpr uint8_t kMicWs = 25;
constexpr uint8_t kMicSd = 34;  // was 33 (no data seen there, 2026-12-05); input only, no pull resistor

}  // namespace pins
