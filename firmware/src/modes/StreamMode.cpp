#include "modes/StreamMode.h"

#include "audio/AudioFormat.h"
#include "diag/Log.h"

namespace {
// Limits catch-up sending, so incoming messages are still read in between.
constexpr int kMaxChunksPerPoll = 4;
}  // namespace

void StreamMode::begin() {
  stream_.onTranscript([this](const char *text) { onTranscript(text); });
}

void StreamMode::handle(ButtonEvent event) {
  if (event == ButtonEvent::Pressed) {
    LOGF("button", "pressed");
    pressed_ = true;
    if (!liveSource_) return;
    if (dictation_ && recording_) {
      release();  // the second press ends a dictation
    } else {
      start();
    }
    return;
  }
  if (event != ButtonEvent::Released) return;

  LOGF("button", "released");
  // Ignore the release of a button that was already held at start-up.
  if (!pressed_) return;
  pressed_ = false;
  if (!liveSource_) {
    start();
  } else if (!dictation_) {
    release();  // the end of hold to talk
  }
}

void StreamMode::start() {
  if (busy_) {
    LOGF("mode", "still working on the last recording, press ignored");
    return;
  }
  if (!wifi_.connected()) {
    LOGF("mode", "not streaming: Wi-Fi is not connected");
    problem_ = "not sent: no WiFi";
    return;
  }
  problem_ = "";
  logHeap("before stream");
  openedAt_ = millis();
  sourceStarted_ = false;
  audioStartedAt_ = audioEndedAt_ = bytesSent_ = longestSendMs_ = largestLagMs_ = 0;
  phrases_ = 0;
  // The microphone starts now, so nothing said while connecting is lost.
  if (liveSource_ && !startSource()) return;
  busy_ = stream_.open();
  recording_ = busy_;
  if (!busy_) source_.stop();
}

bool StreamMode::startSource() {
  if (!source_.start()) return false;
  sourceStarted_ = true;
  audioStartedAt_ = millis();
  return true;
}

void StreamMode::release() {
  if (!busy_ || !recording_) return;
  recording_ = false;
  audioEndedAt_ = millis();
  source_.endRecording();
}

void StreamMode::poll() {
  if (!busy_) return;
  if (dictation_ && recording_ && millis() - openedAt_ >= config::kMaxDictationMs) {
    LOGF("mode", "dictation reached its time limit, stopping");
    release();
  }
  stream_.poll();

  switch (stream_.state()) {
    case SttStream::State::Ready:
      sendAudio();
      break;
    case SttStream::State::Done:
      end(true);
      break;
    case SttStream::State::Failed:
      end(false);
      break;
    default:  // connecting, or waiting for the last transcripts
      break;
  }
}

void StreamMode::sendAudio() {
  // A stored recording starts only once the server is listening.
  if (!sourceStarted_) {
    if (!startSource()) {
      end(false);
      return;
    }
  }
  if (bytesSent_ == 0 && largestLagMs_ == 0) {
    LOGF("mode", "streaming, connected in %lu ms",
         static_cast<unsigned long>(millis() - openedAt_));
    logHeap("stream connected");
  }

  for (int i = 0; i < kMaxChunksPerPoll; ++i) {
    largestLagMs_ = max(largestLagMs_, max(source_.lagMs(), static_cast<uint32_t>(1)));
    const size_t length = source_.read(frame_ + SttStream::kHeadroom, config::kStreamChunkBytes);
    if (length == 0) break;
    const uint32_t before = millis();
    if (!stream_.send(frame_, length)) {
      LOGF("mode", "ERROR: could not send audio");
      end(false);
      return;
    }
    longestSendMs_ = max(longestSendMs_, static_cast<uint32_t>(millis() - before));
    bytesSent_ += length;
  }

  if (source_.failed()) {
    end(false);
  } else if (source_.finished()) {
    if (audioEndedAt_ == 0) audioEndedAt_ = millis();
    LOGF("mode", "all audio sent, waiting for the last phrase");
    if (!stream_.finish()) {
      LOGF("mode", "ERROR: could not send stop");
      end(false);
    }
  }
}

void StreamMode::onTranscript(const char *text) {
  ++phrases_;
  const uint32_t since = audioStartedAt_ ? millis() - audioStartedAt_ : 0;
  LOGF("mode", "phrase %u at %lu ms: \"%s\"", phrases_, static_cast<unsigned long>(since), text);
  logHeap("phrase received");
  // The separating space leads the next phrase instead of ending this one: a
  // space sent as the last key of a phrase sometimes went missing on the host.
  String phrase;
  if (phrases_ > 1) phrase = " ";
  phrase += text;
  output_.type(phrase.c_str());
}

void StreamMode::end(bool ok) {
  source_.stop();
  stream_.close();
  busy_ = false;
  recording_ = false;
  if (!ok) {
    problem_ = "stream failed";
  } else if (phrases_ == 0) {
    problem_ = "no speech heard";
  }
  // Separates this recording's text from the next one's.
  if (addTrailingSpace_ && phrases_ > 0) output_.type(" ");

  const uint32_t now = millis();
  LOGF("mode", "stream %s: %.2f s of audio, %u phrase(s), total %lu ms", ok ? "done" : "FAILED",
       bytesSent_ / static_cast<float>(audio::kBytesPerSecond), phrases_,
       static_cast<unsigned long>(now - openedAt_));
  LOGF("mode", "network: longest send %lu ms, furthest behind %lu ms, finished %ld ms after audio",
       static_cast<unsigned long>(longestSendMs_), static_cast<unsigned long>(largestLagMs_),
       audioEndedAt_ ? static_cast<long>(now - audioEndedAt_) : -1L);
  logHeap("after stream");
}
