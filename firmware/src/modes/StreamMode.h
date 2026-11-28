// Phase 3: on each press and release, stream a recording to the server and type
// each phrase as its transcript arrives.
#pragma once

#include "app_config.h"
#include "audio/PcmSource.h"
#include "input/Button.h"
#include "net/WifiLink.h"
#include "output/TextOutput.h"
#include "stt/SttStream.h"

class StreamMode {
 public:
  // `output` must return quickly (see TypingQueue).
  StreamMode(WifiLink &wifi, SttStream &stream, PcmSource &source, TextOutput &output,
             bool addTrailingSpace)
      : wifi_(wifi),
        stream_(stream),
        source_(source),
        output_(output),
        addTrailingSpace_(addTrailingSpace) {}

  void begin();
  void handle(ButtonEvent event);
  // Call often: moves audio and messages along while a stream is open.
  void poll();
  bool busy() const { return busy_; }

 private:
  void start();
  void sendAudio();
  void onTranscript(const char *text);
  void end(bool ok);

  WifiLink &wifi_;
  SttStream &stream_;
  PcmSource &source_;
  TextOutput &output_;
  const bool addTrailingSpace_;

  bool pressed_ = false;
  bool busy_ = false;
  bool sourceStarted_ = false;
  // Figures for the summary in the log.
  uint32_t openedAt_ = 0;
  uint32_t audioStartedAt_ = 0;
  uint32_t audioEndedAt_ = 0;
  uint32_t bytesSent_ = 0;
  uint32_t longestSendMs_ = 0;
  uint32_t largestLagMs_ = 0;
  unsigned phrases_ = 0;

  uint8_t frame_[SttStream::kHeadroom + config::kStreamChunkBytes];
};
