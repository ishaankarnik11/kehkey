#include "audio/SpikeFilter.h"

#include <string.h>

namespace {
// Samples around a spike that are replaced with it.
constexpr size_t kBefore = 2;
constexpr size_t kAfter = 4;
// Anything longer is real sound and is left alone.
constexpr size_t kMaxRun = 24;
constexpr float kLevelRate = 1.0f / 256.0f;
constexpr float kLowestLevel = 32.0f;
}  // namespace

void SpikeFilter::process(int16_t *samples, size_t count) {
  if (factor_ <= 0.0f || count == 0 || count > kMaxBlock) return;

  // A median is hardly moved by the spikes themselves, unlike an average.
  for (size_t i = 0; i < count; ++i) {
    const float size = samples[i] < 0 ? -static_cast<float>(samples[i]) : samples[i];
    level_ += size > level_ ? level_ * kLevelRate : -level_ * kLevelRate;
    if (level_ < kLowestLevel) level_ = kLowestLevel;
  }

  const size_t total = kDelay + count;
  memcpy(work_ + kDelay, samples, count * sizeof(int16_t));
  float limit = factor_ * level_;
  if (limit < floor_) limit = static_cast<float>(floor_);

  memset(bad_, 0, sizeof(bad_));
  for (size_t i = 0; i < total; ++i) {
    if (-static_cast<float>(work_[i]) <= limit) continue;
    const size_t from = i >= kBefore ? i - kBefore : 0;
    for (size_t j = from; j < total && j <= i + kAfter; ++j) bad_[j] = true;
  }

  for (size_t i = 0; i < count;) {
    if (!bad_[i]) {
      ++i;
      continue;
    }
    size_t end = i;
    while (end < total && bad_[end]) ++end;
    if (end < total && end - i <= kMaxRun) {
      const float first = i > 0 ? work_[i - 1] : lastOut_;
      const float step = (work_[end] - first) / static_cast<float>(end - i + 1);
      for (size_t k = i; k < end; ++k) {
        work_[k] = static_cast<int16_t>(first + step * static_cast<float>(k - i + 1));
      }
      replaced_ += end - i;
    }
    i = end;
  }

  memcpy(samples, work_, count * sizeof(int16_t));
  lastOut_ = work_[count - 1];
  memmove(work_, work_ + count, kDelay * sizeof(int16_t));
}
