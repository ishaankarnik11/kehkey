#include "audio/WavFileSource.h"

#include "audio/AudioFormat.h"
#include "diag/Log.h"

namespace {

uint16_t le16(const uint8_t *p) { return p[0] | (p[1] << 8); }

uint32_t le32(const uint8_t *p) {
  return static_cast<uint32_t>(le16(p)) | (static_cast<uint32_t>(le16(p + 2)) << 16);
}

}  // namespace

bool WavFileSource::begin() {
  // Never format on failure: that would silently hide a missing upload.
  mounted_ = LittleFS.begin(false);
  if (!openAtAudio()) return false;
  LOGF("file", "%s is ready, %.2f s of audio", path_,
       dataBytes_ / static_cast<float>(audio::kBytesPerSecond));
  file_.close();
  return true;
}

bool WavFileSource::openAtAudio() {
  if (!mounted_) {
    LOGF("file", "ERROR: no file system. Run: pio run -t uploadfs");
    return false;
  }
  file_ = LittleFS.open(path_, "r");
  if (!file_) {
    LOGF("file", "ERROR: %s is missing. Run: pio run -t uploadfs", path_);
    return false;
  }
  const char *problem = readHeader();
  if (problem != nullptr) {
    LOGF("file", "ERROR: %s: %s", path_, problem);
    file_.close();
    return false;
  }
  return true;
}

// A WAV file is a RIFF header followed by chunks. ffmpeg puts extra chunks
// before the audio, so the audio does not start at a fixed position.
const char *WavFileSource::readHeader() {
  uint8_t riff[12];
  if (file_.read(riff, sizeof(riff)) != sizeof(riff) || memcmp(riff, "RIFF", 4) != 0 ||
      memcmp(riff + 8, "WAVE", 4) != 0) {
    return "not a WAV file";
  }

  bool formatSeen = false;
  uint8_t chunk[8];
  while (file_.read(chunk, sizeof(chunk)) == sizeof(chunk)) {
    const uint32_t size = le32(chunk + 4);
    const uint32_t remaining = file_.size() - file_.position();

    if (memcmp(chunk, "data", 4) == 0) {
      if (!formatSeen) return "no format information before the audio";
      dataBytes_ = min(size, remaining) & ~1U;  // whole samples only
      return dataBytes_ > 0 ? nullptr : "no audio in the file";
    }

    if (size > remaining) return "damaged WAV file";
    const uint32_t next = file_.position() + size + (size & 1);  // padded to even
    if (memcmp(chunk, "fmt ", 4) == 0) {
      uint8_t format[16];
      if (size < sizeof(format) || file_.read(format, sizeof(format)) != sizeof(format)) {
        return "damaged format information";
      }
      if (le16(format) != 1 || le16(format + 2) != audio::kChannels ||
          le32(format + 4) != audio::kSampleRate ||
          le16(format + 14) != audio::kBitsPerSample) {
        return "must be 16 kHz, mono, 16-bit PCM";
      }
      formatSeen = true;
    }
    if (!file_.seek(next)) break;
  }
  return "no audio found";
}

bool WavFileSource::start() {
  failed_ = false;
  sent_ = 0;
  if (!openAtAudio()) return false;
  startedAt_ = millis();
  return true;
}

size_t WavFileSource::read(uint8_t *buffer, size_t maxBytes) {
  if (!file_ || finished()) return 0;
  const size_t wanted = min(maxBytes, static_cast<size_t>(dataBytes_ - sent_));
  // A microphone delivers a chunk once all of it has been spoken.
  if (millis() - startedAt_ < (sent_ + wanted) / audio::kBytesPerMs) return 0;

  const size_t got = file_.read(buffer, wanted);
  if (got != wanted) {
    LOGF("file", "ERROR: could not read %s", path_);
    failed_ = true;
    return 0;
  }
  sent_ += got;
  return got;
}

uint32_t WavFileSource::lagMs() const {
  const uint32_t elapsed = millis() - startedAt_;
  const uint32_t delivered = sent_ / audio::kBytesPerMs;
  return elapsed > delivered ? elapsed - delivered : 0;
}
