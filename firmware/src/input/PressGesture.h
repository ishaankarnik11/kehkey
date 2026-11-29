// Tells a short press from a long one. Plain C++, so it can be tested on a
// computer.
#pragma once

#include <stdint.h>

#include "input/ButtonEvent.h"

class PressGesture {
 public:
  enum class Result { None, Short, Long };

  explicit PressGesture(uint32_t longMs) : longMs_(longMs) {}

  // Call on every loop with the button's event. A short press is reported on
  // release; a long one as soon as it has lasted long enough.
  Result update(ButtonEvent event, uint32_t now);

 private:
  const uint32_t longMs_;
  uint32_t pressedAt_ = 0;
  bool down_ = false;
  bool reported_ = false;
};
