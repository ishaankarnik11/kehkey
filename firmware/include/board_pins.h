// Every board pin lives here.
#pragma once

#include <stdint.h>

namespace pins {

// The talk button: wired between this pin and GND, active low, using the
// internal pull-up. Do not use a strapping pin (GPIO0, 2, 5, 12 or 15).
// The onboard BOOT button (GPIO0) is now only used to upload firmware.
constexpr uint8_t kButton = 27;

// OLED display on I2C.
constexpr uint8_t kOledSda = 32;
constexpr uint8_t kOledScl = 13;

// MAX4466 analog microphone output. Must be an ADC1 pin (GPIO32 to GPIO39):
// the other ADC cannot be used while Wi-Fi is on. GND goes to GND. See
// docs/wiring-max4466.png.
constexpr uint8_t kMicOut = 34;

// The microphone's VCC is wired to the 3V3 pin: -1. If 3V3 cannot be reached,
// the mic draws so little that a GPIO can power it: give that pin number here.
// Never wire VCC to VIN (5 V).
constexpr int kMicPower = -1;

}  // namespace pins
