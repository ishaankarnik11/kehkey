// Removes the short downward spikes that the radio puts into an analog mic's
// signal, by drawing a straight line across each one.
//
// Plain C++ with no Arduino dependencies, so it can be tried on a computer.
#pragma once

#include <stddef.h>
#include <stdint.h>

class SpikeFilter {
 public:
  static constexpr size_t kMaxBlock = 256;
  static constexpr size_t kDelay = 32;  // samples held back: 2 ms

  // A spike falls below -max(factor * typical level, floor). A factor of 0
  // turns the filter off.
  SpikeFilter(float factor, int floor) : factor_(factor), floor_(floor) {}

  // Filters up to kMaxBlock samples in place. The output is kDelay samples
  // behind the input.
  void process(int16_t *samples, size_t count);
  // Samples replaced since the start.
  uint32_t replaced() const { return replaced_; }

 private:
  const float factor_;
  const int floor_;
  int16_t work_[kDelay + kMaxBlock] = {};  // held-back samples come first
  bool bad_[kDelay + kMaxBlock] = {};
  float level_ = 600.0f;  // running median of the signal's size
  int16_t lastOut_ = 0;
  uint32_t replaced_ = 0;
};
