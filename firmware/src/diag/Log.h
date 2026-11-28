// Serial logging with timestamps and free-memory reports.
#pragma once

#include <Arduino.h>
#include <esp_heap_caps.h>

#define LOGF(tag, fmt, ...) \
  Serial.printf("[%8lu ms] %-6s " fmt "\n", static_cast<unsigned long>(millis()), tag, ##__VA_ARGS__)

// "min ever" and "largest block" matter most: TLS and Wi-Fi need big blocks.
inline void logHeap(const char *stage) {
  LOGF("heap", "%s: free %u, min ever %u, largest block %u", stage,
       static_cast<unsigned>(ESP.getFreeHeap()), static_cast<unsigned>(ESP.getMinFreeHeap()),
       static_cast<unsigned>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT)));
}
