#include "output/TypingQueue.h"

#include <freertos/task.h>

#include "diag/Log.h"

namespace {
constexpr uint32_t kStackBytes = 4096;
constexpr UBaseType_t kPriority = 1;  // the same as the Arduino loop
}  // namespace

bool TypingQueue::begin() {
  queue_ = xQueueCreate(length_, sizeof(char *));
  if (queue_ == nullptr) return false;
  return xTaskCreatePinnedToCore(run, "typing", kStackBytes, this, kPriority, nullptr,
                                 ARDUINO_RUNNING_CORE) == pdPASS;
}

bool TypingQueue::type(const char *text) {
  if (queue_ == nullptr) return false;
  char *copy = strdup(text);
  ++pending_;  // first, so the typing task cannot count it down too early
  if (copy != nullptr && xQueueSend(queue_, &copy, 0) == pdTRUE) return true;
  --pending_;
  failed_ = true;
  free(copy);
  LOGF("typing", "ERROR: phrase dropped, %s", copy == nullptr ? "out of memory" : "queue full");
  return false;
}

void TypingQueue::run(void *self) {
  TypingQueue &queue = *static_cast<TypingQueue *>(self);
  char *text = nullptr;
  for (;;) {
    if (xQueueReceive(queue.queue_, &text, portMAX_DELAY) != pdTRUE) continue;
    // The output logs the reason if it cannot type.
    const bool typed = queue.target_.type(text);
    queue.failed_ = !typed;
    if (typed) {
      LOGF("typing", "done, unused stack %u bytes",
           static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));
    }
    free(text);
    --queue.pending_;
  }
}
