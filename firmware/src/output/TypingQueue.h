// Types on a task of its own, so slow typing never holds up audio streaming.
// Phrases are typed in the order they were queued.
#pragma once

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>

#include "output/TextOutput.h"

class TypingQueue : public TextOutput {
 public:
  TypingQueue(TextOutput &target, size_t length) : target_(target), length_(length) {}

  bool begin();

  bool ready() const override { return target_.ready(); }
  // Returns once the text is queued, not when it has been typed.
  bool type(const char *text) override;

 private:
  static void run(void *self);

  TextOutput &target_;
  const size_t length_;
  QueueHandle_t queue_ = nullptr;
};
