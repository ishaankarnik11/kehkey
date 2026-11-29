#include "input/PressGesture.h"

PressGesture::Result PressGesture::update(ButtonEvent event, uint32_t now) {
  if (event == ButtonEvent::Pressed) {
    down_ = true;
    reported_ = false;
    pressedAt_ = now;
    return Result::None;
  }
  // A release without a press is a button that was already held at start-up.
  if (!down_) return Result::None;

  const bool isLong = now - pressedAt_ >= longMs_;
  if (event == ButtonEvent::Released) {
    down_ = false;
    if (reported_) return Result::None;
    return isLong ? Result::Long : Result::Short;
  }
  if (isLong && !reported_) {
    reported_ = true;
    return Result::Long;
  }
  return Result::None;
}
