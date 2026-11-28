#include "input/Button.h"

void Button::begin() {
  pinMode(pin_, INPUT_PULLUP);
  delay(5);  // let the pull-up settle
  // A button already held at start-up does not count as a press.
  stableDown_ = lastReadingDown_ = digitalRead(pin_) == LOW;
  changedAt_ = millis();
}

ButtonEvent Button::poll() {
  const bool down = digitalRead(pin_) == LOW;
  const uint32_t now = millis();

  if (down != lastReadingDown_) {
    lastReadingDown_ = down;
    changedAt_ = now;
  }
  if (down == stableDown_ || now - changedAt_ < debounceMs_) {
    return ButtonEvent::None;
  }
  stableDown_ = down;
  return down ? ButtonEvent::Pressed : ButtonEvent::Released;
}
