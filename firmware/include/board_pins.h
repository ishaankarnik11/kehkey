// Every board pin lives here.
#pragma once

#include <stdint.h>

namespace pins {

// Active low, uses the internal pull-up. GPIO0 is the onboard BOOT button. It
// is a strapping pin: holding it during reset enters the bootloader.
// For an external button, wire it between a free GPIO and GND and change this.
constexpr uint8_t kButton = 0;

// INMP441 microphone pins are added in phase 4, after the wiring is agreed.

}  // namespace pins
