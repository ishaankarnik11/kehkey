// Types on a task of its own, so slow typing never holds up audio streaming.
// Phrases are typed in the order they were queued.
#pragma once

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>

#include <atomic>

#include "output/TextOutput.h"

class TypingQueue : public TextOutput {
 public:
  TypingQueue(TextOutput &target, size_t length) : target_(target), length_(length) {}

  bool begin();

  bool ready() const override { return target_.ready(); }
  // Returns once the text is queued, not when it has been typed.
  bool type(const char *text) override;
  // True while text is waiting or being typed.
  bool busy() const { return pending_ > 0; }
  // True if the latest text could not be typed.
  bool failed() const { return failed_; }

 private:
  static void run(void *self);

  TextOutput &target_;
  const size_t length_;
  QueueHandle_t queue_ = nullptr;
  std::atomic<int> pending_{0};
  std::atomic<bool> failed_{false};
};
