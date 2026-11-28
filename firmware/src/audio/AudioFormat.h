// The one audio format that is streamed (see server/API.md): 16 kHz, mono,
// signed 16-bit little-endian PCM.
#pragma once

#include <stdint.h>

namespace audio {

constexpr uint32_t kSampleRate = 16000;
constexpr uint16_t kChannels = 1;
constexpr uint16_t kBitsPerSample = 16;
constexpr uint32_t kBytesPerSecond = kSampleRate * kChannels * (kBitsPerSample / 8);
constexpr uint32_t kBytesPerMs = kBytesPerSecond / 1000;

}  // namespace audio
