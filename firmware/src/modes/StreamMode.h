// Streams a recording to the server and types each phrase as its transcript
// arrives. Either hold to talk (live microphone), or press and release to play
// a stored recording.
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
             bool addTrailingSpace, bool holdToTalk)
      : wifi_(wifi),
        stream_(stream),
        source_(source),
        output_(output),
        addTrailingSpace_(addTrailingSpace),
        holdToTalk_(holdToTalk) {}

  enum class Activity { Idle, Listening, Finishing };

  void begin();
  void handle(ButtonEvent event);
  // Call often: moves audio and messages along while a stream is open.
  void poll();
  bool busy() const { return busy_; }
  Activity activity() const {
    if (!busy_) return Activity::Idle;
    return audioEndedAt_ == 0 ? Activity::Listening : Activity::Finishing;
  }
  // What went wrong with the last recording, in a few words, or "".
  const char *problem() const { return problem_; }

 private:
  void start();
  bool startSource();
  void release();
  void sendAudio();
  void onTranscript(const char *text);
  void end(bool ok);

  WifiLink &wifi_;
  SttStream &stream_;
  PcmSource &source_;
  TextOutput &output_;
  const bool addTrailingSpace_;
  const bool holdToTalk_;

  const char *problem_ = "";
  bool pressed_ = false;
  bool busy_ = false;
  bool recording_ = false;  // this press started the current recording
  bool sourceStarted_ = false;
  // Figures for the summary in the log.
  uint32_t openedAt_ = 0;
  uint32_t audioStartedAt_ = 0;
  uint32_t audioEndedAt_ = 0;  // release (hold to talk) or end of the file
  uint32_t bytesSent_ = 0;
  uint32_t longestSendMs_ = 0;
  uint32_t largestLagMs_ = 0;
  unsigned phrases_ = 0;

  uint8_t frame_[SttStream::kHeadroom + config::kStreamChunkBytes];
};
